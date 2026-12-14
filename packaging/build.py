"""Build, smoke-test and package the standalone dubilant executable.

Run it with the build dependency group installed, for example:

    uv run --group build python packaging/build.py fetch-ffmpeg
    uv run --group build python packaging/build.py build --dist-dir dist --work-dir build
    uv run --group build python packaging/build.py smoke dist/dubilant
    uv run --group build python packaging/build.py package dist/dubilant --out-dir release
    uv run --group build python packaging/build.py glibc dist/dubilant --max 2.35

On Windows 'build' also produces dubilant-gui.exe next to dubilant.exe (the launcher that
opens the window without a terminal). 'smoke' needs a display for the window self-test; on a
headless Linux machine run it under 'xvfb-run -a'.

The script never invokes a shell. Only fetch-ffmpeg uses the network, to download the
FFmpeg archive pinned in packaging/ffmpeg.toml and verify its SHA256 (ADR 005). Deno comes
from the build dependency group, pinned by version and hash in uv.lock (ADR 006).
"""

import argparse
import ast
import hashlib
import importlib.metadata
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import urllib.request
import zipfile
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import IO

ROOT = Path(__file__).resolve().parents[1]
ENTRY_SCRIPT = ROOT / "packaging" / "pyinstaller_entry.py"
LAUNCHER_SCRIPT = ROOT / "packaging" / "gui_launcher.py"
LAUNCHER_NAME = "dubilant-gui.exe"
SMOKE_TIMEOUT_SECONDS = 120
FFMPEG_PINS = ROOT / "packaging" / "ffmpeg.toml"
FFMPEG_DOWNLOAD_DIR = ROOT / "build" / "ffmpeg-download"
FFMPEG_DOWNLOAD_ATTEMPTS = 3
FFMPEG_LIBRARIES = (
    "avcodec",
    "avdevice",
    "avfilter",
    "avformat",
    "avutil",
    "swresample",
    "swscale",
)
# Data files of yt-dlp-ejs that yt-dlp's own PyInstaller hook must have collected.
SOLVER_SCRIPTS = ("yt_dlp_ejs/yt/solver/core.min.js", "yt_dlp_ejs/yt/solver/lib.min.js")
# Part of glibc: a copy from the build host must not shadow the one on the user's machine.
HOST_LIBRARIES = ("libmvec.so.1",)
# Read by packaging/pyinstaller_entry.py: run the bundled-programs self-tests in this directory.
SELFTEST_VARIABLE = "_DUBILANT_PACKAGING_SELFTEST"
# Read by the entry point and the Windows launcher: build the window with fake services.
GUI_SELFTEST_VARIABLE = "_DUBILANT_GUI_SELFTEST"
EXPECTED_COMMANDS = ("inspect", "formats", "download", "browsers", "gui")
# The one line 'dubilant gui' prints without a display (dubilant/presentation/gui/app.py).
NO_DISPLAY_LINE = "No graphical display is available. Use 'dubilant --help' for terminal commands."
DISPLAY_VARIABLES = ("DISPLAY", "WAYLAND_DISPLAY")
PE_GUI_SUBSYSTEM = 2
# Third-party notices shipped next to the executable: (source below packaging/, archive name).
NOTICE_FILES = (
    ("THIRD_PARTY_NOTICES.md", "THIRD_PARTY_NOTICES.md"),
    ("licenses/LGPL-3.0.txt", "licenses/LGPL-3.0.txt"),
    ("licenses/GPL-3.0.txt", "licenses/GPL-3.0.txt"),
    ("licenses/Deno-LICENSE.txt", "licenses/Deno-LICENSE.txt"),
    ("licenses/V8-LICENSE.txt", "licenses/V8-LICENSE.txt"),
    ("licenses/ICU-LICENSE.txt", "licenses/ICU-LICENSE.txt"),
    ("licenses/Apache-2.0.txt", "licenses/Apache-2.0.txt"),
    ("licenses/yt-dlp-ejs-LICENSE.txt", "licenses/yt-dlp-ejs-LICENSE.txt"),
)
# Typer and Rich force terminal output (colors, boxes) when these are set, which is
# the case on GitHub Actions runners. The smoke test needs plain text.
SMOKE_UNSET_VARIABLES = (
    "GITHUB_ACTIONS",
    "FORCE_COLOR",
    "PY_COLORS",
    "CLICOLOR_FORCE",
    "TTY_COMPATIBLE",
    "TTY_INTERACTIVE",
    "JUPYTER_COLUMNS",
    "JUPYTER_LINES",
    "LINES",
    SELFTEST_VARIABLE,
    GUI_SELFTEST_VARIABLE,
)
# The real fix is removing the variables above; _TYPER_FORCE_DISABLE_TERMINAL is a private
# Typer switch kept as an extra safeguard and may stop having an effect in a future release.
SMOKE_VARIABLES = {
    "NO_COLOR": "1",
    "COLUMNS": "200",
    "TERM": "dumb",
    "PYTHONIOENCODING": "utf-8",
    "_TYPER_FORCE_DISABLE_TERMINAL": "1",
}
ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
SMOKE_OUTPUT_LIMIT = 2000


def project_version() -> str:
    with (ROOT / "pyproject.toml").open("rb") as file:
        version = tomllib.load(file)["project"]["version"]
    if not isinstance(version, str):
        raise SystemExit("pyproject.toml [project].version must be a string")
    return version


def platform_label() -> str:
    system = {"linux": "linux", "win32": "windows"}.get(sys.platform)
    machine = platform.machine().lower()
    if system is None or machine not in {"x86_64", "amd64"}:
        raise SystemExit(f"Unsupported build platform: {sys.platform}/{platform.machine()}")
    return f"{system}-x86_64"


@dataclass(frozen=True)
class FfmpegPin:
    """One pinned FFmpeg archive from packaging/ffmpeg.toml."""

    url: str
    asset: str
    sha256: str


def ffmpeg_pin(label: str) -> FfmpegPin:
    with FFMPEG_PINS.open("rb") as file:
        pins = tomllib.load(file)
    asset = str(pins[label]["asset"])
    return FfmpegPin(f"{pins['release_url']}/{asset}", asset, str(pins[label]["sha256"]))


def verify_ffmpeg_archive(archive: Path, sha256: str) -> None:
    """Fail unless the archive exists and matches the pinned hash."""
    if not archive.is_file():
        raise SystemExit(f"{archive} not found; run 'packaging/build.py fetch-ffmpeg' first")
    with archive.open("rb") as handle:
        actual = hashlib.file_digest(handle, "sha256").hexdigest()
    if actual != sha256:
        raise SystemExit(f"SHA256 mismatch for {archive.name}: expected {sha256}, got {actual}")


def fetch_ffmpeg(download_dir: Path, pin: FfmpegPin) -> Path:
    """Download the pinned archive, keeping it only when its SHA256 matches."""
    download_dir.mkdir(parents=True, exist_ok=True)
    archive = download_dir / pin.asset
    partial = download_dir / f"{pin.asset}.part"
    if archive.is_file():
        try:
            verify_ffmpeg_archive(archive, pin.sha256)
        except SystemExit as error:
            print(f"Discarding the cached archive: {error}")
            archive.unlink()
        else:
            print(f"Using the verified archive {archive}")
            return archive

    for attempt in range(1, FFMPEG_DOWNLOAD_ATTEMPTS + 1):
        try:
            with urllib.request.urlopen(pin.url, timeout=60) as response:
                with partial.open("wb") as handle:
                    shutil.copyfileobj(response, handle)
            verify_ffmpeg_archive(partial, pin.sha256)
        except (OSError, SystemExit) as error:
            partial.unlink(missing_ok=True)
            print(f"Download attempt {attempt} of {pin.url} failed: {error}")
        else:
            partial.replace(archive)
            print(f"Downloaded and verified {archive}")
            return archive
    raise SystemExit(f"Could not download a verified copy of {pin.asset}")


def ffmpeg_members(names: Iterable[str], asset: str, label: str) -> dict[str, str]:
    """Map the archive members to bundle to their paths below the ffmpeg directory.

    Output names are rebuilt from strict patterns, so member names never choose a path.
    """
    root = re.escape(asset.removesuffix(".tar.xz").removesuffix(".zip"))
    libraries = "|".join(FFMPEG_LIBRARIES)
    if label == "windows-x86_64":
        program = re.compile(rf"{root}/bin/(ffmpeg|ffprobe)\.exe")
        library = re.compile(rf"{root}/bin/({libraries})-(\d+)\.dll")
    else:
        program = re.compile(rf"{root}/bin/(ffmpeg|ffprobe)")
        # The regular file behind the soname symlink, stored under the soname.
        library = re.compile(rf"{root}/lib/lib({libraries})\.so\.(\d+)\.\d+\.\d+")

    members: dict[str, str] = {}
    found: list[str] = []
    for name in names:
        if match := program.fullmatch(name):
            members[name] = f"bin/{name.rsplit('/', 1)[1]}"
        elif match := library.fullmatch(name):
            base, major = match.group(1), match.group(2)
            members[name] = (
                f"bin/{base}-{major}.dll"
                if label == "windows-x86_64"
                else f"lib/lib{base}.so.{major}"
            )
        else:
            continue
        found.append(match.group(1))

    expected = sorted(("ffmpeg", "ffprobe", *FFMPEG_LIBRARIES))
    if sorted(found) != expected:
        raise SystemExit(f"Unexpected content in {asset}: found {sorted(found)}")
    return members


def extract_ffmpeg(archive: Path, destination: Path, label: str) -> list[Path]:
    """Extract only ffmpeg, ffprobe and their libraries from a verified archive."""
    shutil.rmtree(destination, ignore_errors=True)
    extracted: list[Path] = []

    def write(relative: str, source: IO[bytes]) -> None:
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("wb") as handle:
            shutil.copyfileobj(source, handle)
        target.chmod(0o755)
        extracted.append(target)

    if archive.name.endswith(".zip"):
        with zipfile.ZipFile(archive) as zip_file:
            for name, relative in ffmpeg_members(zip_file.namelist(), archive.name, label).items():
                with zip_file.open(name) as source:
                    write(relative, source)
    else:
        with tarfile.open(archive, "r:xz") as tar_file:
            regular = {member.name: member for member in tar_file if member.isfile()}
            for name, relative in ffmpeg_members(regular, archive.name, label).items():
                source = tar_file.extractfile(regular[name])
                if source is None:
                    raise SystemExit(f"Cannot read {name} from {archive.name}")
                with source:
                    write(relative, source)
    return sorted(extracted)


def bundle_path(extracted: Path) -> str:
    """Path inside the executable of an extracted FFmpeg file."""
    return f"ffmpeg/{extracted.parent.name}/{extracted.name}"


def find_deno() -> Path:
    """Return the Deno of the pinned build dependency, after checking that it is that one."""
    from deno import find_deno_bin

    executable = Path(find_deno_bin())
    expected = f"deno {importlib.metadata.version('deno')} "
    result = subprocess.run(
        [str(executable), "--version"], capture_output=True, text=True, check=False
    )
    if result.returncode != 0 or not result.stdout.startswith(expected):
        raise SystemExit(f"{executable} is not the locked {expected.strip()}")
    return executable


def exclude_binaries(spec: str, names: set[str]) -> str:
    """Drop the named top-level binaries from a generated PyInstaller spec.

    PyInstaller collects the dependencies of ffmpeg a second time at the top level, which
    would ship every FFmpeg library twice.
    """
    marker = "pyz = PYZ("
    if spec.count(marker) != 1:
        raise SystemExit("Unexpected PyInstaller spec layout")
    excluded = ", ".join(repr(name) for name in sorted(names))
    line = f"a.binaries = [entry for entry in a.binaries if entry[0] not in {{{excluded}}}]\n"
    return spec.replace(marker, line + marker)


def check_bundled_names(
    names: Iterable[str], expected: Iterable[str], libraries: Iterable[str]
) -> None:
    present = {name.replace("\\", "/") for name in names}
    missing = sorted(set(expected) - present)
    if missing:
        raise SystemExit(f"Programs missing from the executable: {', '.join(missing)}")
    duplicated = sorted(set(libraries) & present)
    if duplicated:
        raise SystemExit(f"FFmpeg libraries bundled twice: {', '.join(duplicated)}")
    shipped = sorted(name for name in present if name.rsplit("/", 1)[-1] in HOST_LIBRARIES)
    if shipped:
        raise SystemExit(f"Host libraries must not be bundled: {', '.join(shipped)}")


def check_solver_scripts(names: Iterable[str]) -> None:
    missing = sorted(set(SOLVER_SCRIPTS) - {name.replace("\\", "/") for name in names})
    if missing:
        raise SystemExit(f"Solver scripts missing from the executable: {', '.join(missing)}")


def check_tk_bundle(binaries: Iterable[str], names: Iterable[str]) -> None:
    """Require the Tkinter extension, the Tcl and Tk libraries and their script folders."""
    files = [name.replace("\\", "/").rsplit("/", 1)[-1] for name in binaries]
    present = {name.replace("\\", "/") for name in names}
    patterns = {
        "_tkinter": r"_tkinter(\.[\w-]+)*\.(so|pyd)",
        "Tcl library": r"(lib)?tcl[89][\d.]*t?\.(so|dll)",
        "Tk library": r"(lib)?(tcl9)?tk[89][\d.]*t?\.(so|dll)",
    }
    missing = [
        label
        for label, pattern in patterns.items()
        if not any(re.fullmatch(pattern, file) for file in files)
    ]
    missing += [name for name in ("_tcl_data/init.tcl", "_tk_data/tk.tcl") if name not in present]
    if missing:
        raise SystemExit(f"Tk files missing from the executable: {', '.join(missing)}")


def check_bundle(executable: Path, expected: list[str], libraries: set[str]) -> None:
    """Read the executable's own table of contents and require every bundled file."""
    from PyInstaller.archive.readers import CArchiveReader

    contents = CArchiveReader(str(executable)).toc
    # Typecode "b" is a real binary; a symlink or data entry would not satisfy the check.
    binaries = [name for name, entry in contents.items() if entry[-1] == "b"]
    check_bundled_names(binaries, expected, libraries)
    check_solver_scripts(contents)
    check_tk_bundle(binaries, contents)
    print(
        f"Bundled files: {len(expected)} programs and libraries and "
        f"{len(SOLVER_SCRIPTS)} solver scripts and Tcl/Tk present in {executable.name}: OK"
    )


def build(
    dist_dir: Path, work_dir: Path, secretstorage: str, download_dir: Path = FFMPEG_DOWNLOAD_DIR
) -> Path:
    label = platform_label()
    pin = ffmpeg_pin(label)
    archive = download_dir / pin.asset
    verify_ffmpeg_archive(archive, pin.sha256)
    ffmpeg_files = extract_ffmpeg(archive, work_dir / "ffmpeg", label)
    deno = find_deno()
    ffmpeg_options = [
        option
        for file in ffmpeg_files
        for option in ("--add-binary", f"{file}{os.pathsep}ffmpeg/{file.parent.name}")
    ]
    libraries = {file.name for file in ffmpeg_files if file.stem not in ("ffmpeg", "ffprobe")}
    # A spec is generated first because no command line option can drop collected binaries.
    spec_command = [
        sys.executable,
        "-m",
        "PyInstaller.utils.cliutils.makespec",
        "--onefile",
        "--name",
        "dubilant",
        "--copy-metadata",
        "dubilant",
        # The CLI needs its console; this only hides it where Windows allows (Windows 10).
        *(("--hide-console", "hide-early") if label == "windows-x86_64" else ()),
        *ffmpeg_options,
        "--add-binary",
        f"{deno}{os.pathsep}deno",
        "--specpath",
        str(work_dir),
        str(ENTRY_SCRIPT),
    ]
    subprocess.run(spec_command, check=True, cwd=ROOT)
    spec = work_dir / "dubilant.spec"
    spec.write_text(
        exclude_binaries(spec.read_text(encoding="utf-8"), libraries | set(HOST_LIBRARIES)),
        encoding="utf-8",
    )
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--distpath",
        str(dist_dir),
        "--workpath",
        str(work_dir),
        str(spec),
    ]
    subprocess.run(command, check=True, cwd=ROOT)

    executable = dist_dir / ("dubilant.exe" if sys.platform == "win32" else "dubilant")
    if not executable.is_file():
        raise SystemExit(f"PyInstaller did not produce {executable}")
    check_secretstorage(work_dir, secretstorage)
    programs = [bundle_path(file) for file in ffmpeg_files]
    check_bundle(executable, [*programs, f"deno/{deno.name}"], libraries)
    if label == "windows-x86_64":
        build_launcher(dist_dir, work_dir)
    return executable


def build_launcher(dist_dir: Path, work_dir: Path) -> Path:
    """Build the small windowed program that opens the window on Windows."""
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--name",
        Path(LAUNCHER_NAME).stem,
        "--distpath",
        str(dist_dir),
        "--workpath",
        str(work_dir),
        "--specpath",
        str(work_dir),
        str(LAUNCHER_SCRIPT),
    ]
    subprocess.run(command, check=True, cwd=ROOT)
    launcher = dist_dir / LAUNCHER_NAME
    if not launcher.is_file():
        raise SystemExit(f"PyInstaller did not produce {launcher}")
    return launcher


def check_secretstorage(work_dir: Path, expectation: str) -> None:
    """Verify the frozen-module table matches the expected secretstorage policy."""
    if expectation == "ignore":
        return
    table = work_dir / "dubilant" / "PYZ-00.toc"
    if not table.is_file():
        raise SystemExit(f"Cannot verify secretstorage: {table} was not generated")
    bundled = (
        re.search(r"^\s*\('secretstorage'", table.read_text(encoding="utf-8"), re.M) is not None
    )
    if expectation == "required" and not bundled:
        raise SystemExit("secretstorage is missing from the executable but is required")
    if expectation == "forbidden" and bundled:
        raise SystemExit("secretstorage is bundled in the executable but is forbidden")
    if expectation == "required":
        warnings = work_dir / "dubilant" / "warn-dubilant.txt"
        missing = re.compile(r"^missing module named '?secretstorage\b", re.M)
        if warnings.is_file() and missing.search(warnings.read_text(encoding="utf-8")):
            raise SystemExit("PyInstaller reported secretstorage as a missing module")
    print(f"secretstorage policy '{expectation}': OK (bundled={bundled})")


def version_key(version: str) -> tuple[int, ...]:
    return tuple(int(part) for part in version.split("."))


def highest_glibc(binary: Path) -> str | None:
    """Return the highest GLIBC_x.y symbol version referenced by an ELF file."""
    result = subprocess.run(
        ["objdump", "-T", str(binary)], capture_output=True, text=True, check=False
    )
    if result.returncode != 0:
        raise SystemExit(f"objdump failed for {binary}: {result.stderr.strip()}")
    versions = set(re.findall(r"GLIBC_(\d+(?:\.\d+)+)", result.stdout))
    return max(versions, key=version_key) if versions else None


def check_glibc(executable: Path, work_dir: Path, maximum: str) -> None:
    """Fail when the executable or any bundled shared library needs a newer glibc."""
    table = work_dir / "dubilant" / "Analysis-00.toc"
    if not table.is_file():
        raise SystemExit(f"Cannot verify glibc: {table} was not generated")
    analysis = ast.literal_eval(table.read_text(encoding="utf-8"))
    libraries = {
        Path(entry[1])
        for section in analysis
        if isinstance(section, list)
        for entry in section
        if isinstance(entry, tuple)
        and len(entry) == 3
        and entry[2] in ("BINARY", "EXTENSION")
        # Not shipped: removed from the spec before the executable is assembled.
        and entry[0] not in HOST_LIBRARIES
    }
    ffmpeg_files = {path for path in (work_dir / "ffmpeg").rglob("*") if path.is_file()}
    if not ffmpeg_files or not ffmpeg_files <= libraries:
        raise SystemExit("Cannot verify glibc: the bundled FFmpeg is not part of the analysis")
    destinations = {
        entry[0]
        for section in analysis
        if isinstance(section, list)
        for entry in section
        if isinstance(entry, tuple) and len(entry) == 3 and entry[2] == "BINARY"
    }
    if "deno/deno" not in destinations:
        raise SystemExit("Cannot verify glibc: the bundled Deno is not part of the analysis")
    offenders: list[str] = []
    checked = 0
    for binary in sorted({executable, *libraries}):
        if not binary.is_file():
            raise SystemExit(f"Cannot verify glibc: {binary} does not exist")
        with binary.open("rb") as handle:
            if handle.read(4) != b"\x7fELF":
                continue
        checked += 1
        highest = highest_glibc(binary)
        if highest is not None and version_key(highest) > version_key(maximum):
            offenders.append(f"{binary} needs GLIBC_{highest}")
    if offenders:
        details = "\n  ".join(offenders)
        raise SystemExit(f"Binaries newer than glibc {maximum}:\n  {details}")
    print(f"glibc check: {checked} ELF files need at most GLIBC_{maximum}: OK")


def smoke_environment(base: Mapping[str, str]) -> dict[str, str]:
    """Environment for the smoke test: plain, deterministic output whatever the runner sets."""
    environment = {k: v for k, v in base.items() if k not in SMOKE_UNSET_VARIABLES}
    environment.update(SMOKE_VARIABLES)
    return environment


def strip_ansi(text: str) -> str:
    return ANSI_ESCAPE.sub("", text)


def windows_subsystem(executable: Path) -> int | None:
    """Read the subsystem field of a Windows program; None when it is not one."""
    try:
        with executable.open("rb") as handle:
            if handle.read(2) != b"MZ":
                return None
            handle.seek(0x3C)
            header = int.from_bytes(handle.read(4), "little")
            handle.seek(header)
            if handle.read(4) != b"PE\x00\x00":
                return None
            # 20 bytes of COFF header, then offset 68 of the optional header (PE32 and PE32+).
            handle.seek(header + 4 + 20 + 68)
            field = handle.read(2)
    except OSError:
        return None
    return int.from_bytes(field, "little") if len(field) == 2 else None


def run_executable(
    executable: Path,
    *args: str,
    extra_environment: Mapping[str, str] | None = None,
    without: tuple[str, ...] = (),
) -> subprocess.CompletedProcess[str]:
    environment = smoke_environment(os.environ)
    for name in without:
        environment.pop(name, None)
    environment.update(extra_environment or {})
    return subprocess.run(
        [str(executable), *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        stdin=subprocess.DEVNULL,
        timeout=SMOKE_TIMEOUT_SECONDS,
        env=environment,
        check=False,
    )


def smoke(executable: Path) -> None:
    """Offline checks of the frozen executable; nothing here downloads media."""
    expected_version = f"dubilant {project_version()}"
    failures: list[str] = []

    def expect(label: str, ok: bool, result: subprocess.CompletedProcess[str]) -> None:
        status = "ok" if ok else "FAILED"
        print(f"[{status}] {label} (exit {result.returncode})")
        if not ok:
            failures.append(label)
            print(f"  stdout: {strip_ansi(result.stdout).strip()[:SMOKE_OUTPUT_LIMIT]}")
            print(f"  stderr: {strip_ansi(result.stderr).strip()[:SMOKE_OUTPUT_LIMIT]}")

    version = run_executable(executable, "--version")
    expect(
        f"--version prints exactly '{expected_version}'",
        version.returncode == 0 and version.stdout.strip() == expected_version,
        version,
    )

    help_result = run_executable(executable, "--help")
    help_text = strip_ansi(help_result.stdout)
    expect(
        "--help exits 0 with 'Usage: dubilant' and all commands",
        help_result.returncode == 0
        and "Usage: dubilant" in help_text
        and all(command in help_text for command in EXPECTED_COMMANDS),
        help_result,
    )

    browsers = run_executable(executable, "browsers")
    expect("browsers exits 0", browsers.returncode == 0, browsers)

    unsupported = run_executable(executable, "inspect", "https://example.com/x")
    expect(
        "inspect of an unsupported URL exits 1 without a traceback",
        unsupported.returncode == 1 and "Traceback" not in unsupported.stderr,
        unsupported,
    )

    with tempfile.TemporaryDirectory() as temporary:
        # An empty PATH leaves the bundled programs as the only ones that can be found.
        empty_path = Path(temporary) / "empty-path"
        empty_path.mkdir()
        selftest = run_executable(
            executable,
            extra_environment={
                "PATH": str(empty_path),
                SELFTEST_VARIABLE: str(Path(temporary) / "selftest"),
            },
        )
    expect(
        "bundled FFmpeg is found, encodes MP3 and merges video with audio",
        selftest.returncode == 0 and "FFmpeg self-test passed" in selftest.stdout,
        selftest,
    )
    expect(
        "bundled Deno is found and runs the YouTube solver scripts",
        selftest.returncode == 0 and "JavaScript self-test passed" in selftest.stdout,
        selftest,
    )
    print(strip_ansi(selftest.stdout).strip()[:SMOKE_OUTPUT_LIMIT])

    window = run_executable(executable, extra_environment={GUI_SELFTEST_VARIABLE: "1"})
    expect(
        "bundled Tk builds the window (needs a display)",
        window.returncode == 0 and "GUI self-test passed" in window.stdout,
        window,
    )

    if sys.platform == "linux":
        headless = run_executable(executable, "gui", without=DISPLAY_VARIABLES)
        expect(
            "gui without a display exits 1 with one line and no traceback",
            headless.returncode == 1 and headless.stderr.strip() == NO_DISPLAY_LINE,
            headless,
        )

    if sys.platform == "win32":
        launcher = executable.with_name(LAUNCHER_NAME)
        launched = run_executable(launcher, extra_environment={GUI_SELFTEST_VARIABLE: "1"})
        expect(
            f"{LAUNCHER_NAME} is a windowed program",
            windows_subsystem(launcher) == PE_GUI_SUBSYSTEM,
            launched,
        )
        expect(
            f"{LAUNCHER_NAME} starts the window and returns its exit code",
            launched.returncode == 0,
            launched,
        )

    if failures:
        raise SystemExit(f"Smoke test failed: {', '.join(failures)}")
    print("Smoke test passed.")


def package(executable: Path, out_dir: Path) -> Path:
    version = project_version()
    label = platform_label()
    stem = f"dubilant-{version}-{label}"
    executable_name = "dubilant.exe" if sys.platform == "win32" else "dubilant"
    members = [
        (executable, f"{stem}/{executable_name}", 0o755),
        *(
            [(executable.with_name(LAUNCHER_NAME), f"{stem}/{LAUNCHER_NAME}", 0o755)]
            if sys.platform == "win32"
            else []
        ),
        (ROOT / "LICENSE", f"{stem}/LICENSE", 0o644),
        (ROOT / "README.md", f"{stem}/README.md", 0o644),
        *((ROOT / "packaging" / source, f"{stem}/{name}", 0o644) for source, name in NOTICE_FILES),
    ]
    out_dir.mkdir(parents=True, exist_ok=True)

    if sys.platform == "win32":
        archive = out_dir / f"{stem}.zip"
        with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_DEFLATED) as zip_file:
            for source, name, _mode in members:
                zip_file.write(source, name)
    else:
        archive = out_dir / f"{stem}.tar.gz"
        with tarfile.open(archive, "w:gz") as tar_file:
            for source, name, mode in members:
                info = tar_file.gettarinfo(str(source), arcname=name)
                info.uid = info.gid = 0
                info.uname = info.gname = ""
                info.mode = mode
                with source.open("rb") as handle:
                    tar_file.addfile(info, handle)
    print(f"Created {archive}")
    return archive


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    fetch_parser = commands.add_parser(
        "fetch-ffmpeg", help="Download and verify the pinned FFmpeg archive (uses the network)"
    )
    fetch_parser.add_argument("--download-dir", type=Path, default=FFMPEG_DOWNLOAD_DIR)

    build_parser = commands.add_parser("build", help="Build the onefile executable")
    build_parser.add_argument("--ffmpeg-download-dir", type=Path, default=FFMPEG_DOWNLOAD_DIR)
    build_parser.add_argument("--dist-dir", type=Path, default=ROOT / "dist")
    build_parser.add_argument("--work-dir", type=Path, default=ROOT / "build")
    build_parser.add_argument(
        "--secretstorage",
        choices=("required", "forbidden", "ignore"),
        default="ignore",
        help="Assert whether secretstorage must be bundled (Linux) or must not be (Windows).",
    )

    smoke_parser = commands.add_parser("smoke", help="Run offline checks against an executable")
    smoke_parser.add_argument("executable", type=Path)

    glibc_parser = commands.add_parser(
        "glibc", help="Check the Linux executable and bundled libraries against a glibc ceiling"
    )
    glibc_parser.add_argument("executable", type=Path)
    glibc_parser.add_argument("--work-dir", type=Path, default=ROOT / "build")
    glibc_parser.add_argument("--max", default="2.35", dest="maximum")

    package_parser = commands.add_parser("package", help="Create the release archive")
    package_parser.add_argument("executable", type=Path)
    package_parser.add_argument("--out-dir", type=Path, default=ROOT / "release")

    arguments = parser.parse_args()
    if arguments.command == "fetch-ffmpeg":
        fetch_ffmpeg(arguments.download_dir.resolve(), ffmpeg_pin(platform_label()))
    elif arguments.command == "build":
        build(
            arguments.dist_dir.resolve(),
            arguments.work_dir.resolve(),
            arguments.secretstorage,
            arguments.ffmpeg_download_dir.resolve(),
        )
    elif arguments.command == "smoke":
        smoke(arguments.executable.resolve())
    elif arguments.command == "glibc":
        check_glibc(arguments.executable.resolve(), arguments.work_dir.resolve(), arguments.maximum)
    else:
        package(arguments.executable.resolve(), arguments.out_dir.resolve())


if __name__ == "__main__":
    main()
