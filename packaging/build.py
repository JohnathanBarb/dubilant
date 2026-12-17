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

On macOS (Apple Silicon only, ADR 008) FFmpeg is compiled from source and the result is an
application folder instead of one executable:

    uv run --group build python packaging/build.py fetch-ffmpeg       # the three sources
    uv run --group build python packaging/build.py compile-ffmpeg
    uv run --group build python packaging/build.py build --secretstorage forbidden
    uv run --group build python packaging/build.py package dist/dubilant.app --out-dir release
    uv run --group build python packaging/build.py smoke release/dubilant-X.Y.Z-macos-arm64.zip
    uv run --group build python packaging/build.py package-ffmpeg-source --out-dir release

The script never invokes a shell. Only fetch-ffmpeg uses the network, to download the
archives pinned in packaging/ffmpeg.toml and verify their SHA256 (ADR 005, ADR 008). Deno
comes from the build dependency group, pinned by version and hash in uv.lock (ADR 006).
"""

import argparse
import ast
import gzip
import hashlib
import importlib.metadata
import io
import lzma
import os
import platform
import re
import shutil
import ssl
import struct
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import urllib.error
import urllib.request
import zipfile
import zlib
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
# Shipped only with the macOS application, whose FFmpeg is compiled with LAME and Opus.
MACOS_NOTICE_FILES = (
    ("licenses/LGPL-2.1.txt", "licenses/LGPL-2.1.txt"),
    ("licenses/LAME-LGPL-2.0.txt", "licenses/LAME-LGPL-2.0.txt"),
    ("licenses/Opus-LICENSE.txt", "licenses/Opus-LICENSE.txt"),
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

# macOS (ADR 008, F005). Only Apple Silicon is built.
MACOS_LABEL = "macos-arm64"
MACOS_APP = "dubilant.app"
MACOS_PROGRAM = f"{MACOS_APP}/Contents/MacOS/dubilant"
MACOS_BUNDLE_IDENTIFIER = "io.github.johnathanbarb.dubilant"
MACOS_MINIMUM_SYSTEM = (12, 0, 0)
MACOS_FFMPEG_DIR = ROOT / "build" / "ffmpeg-macos"
# Compiled in this order: FFmpeg needs the other two.
MACOS_SOURCE_NAMES = ("lame", "opus", "ffmpeg")
# What a program of ours may link to: the system, nothing else (FR-006).
MACOS_SYSTEM_PREFIXES = ("/usr/lib/", "/System/Library/")
MACOS_FFMPEG_PROGRAMS = ("ffmpeg", "ffprobe")
MACOS_SOURCE_ARCHIVE_BUILD_TEXT = (
    "Corresponding source of the FFmpeg, LAME and Opus programs inside dubilant.app\n"
    "(see THIRD_PARTY_NOTICES.md). The three archives were checked against the SHA256 in\n"
    "packaging/ffmpeg.toml. To rebuild the programs on an Apple Silicon Mac with the Xcode\n"
    "command line tools, put the archives in one folder and run, from a copy of the dubilant\n"
    "sources:\n\n"
    "    uv run --group build python packaging/build.py compile-ffmpeg --download-dir FOLDER\n"
)
# Mach-O files (the format of programs and libraries on macOS).
MACHO_MAGIC_64_LITTLE_ENDIAN = b"\xcf\xfa\xed\xfe"
MACHO_FAT_MAGICS = (b"\xca\xfe\xba\xbe", b"\xca\xfe\xba\xbf")
MACHO_CPU_TYPES = {0x0100000C: "arm64", 0x01000007: "x86_64"}
MACHO_LC_VERSION_MIN_MACOSX = 0x24
MACHO_LC_BUILD_VERSION = 0x32
MACHO_PLATFORM_MACOS = 1
MACHO_DYLIB_COMMANDS = frozenset({0x0C, 0x20, 0x80000018, 0x8000001F, 0x80000023})


def project_version() -> str:
    with (ROOT / "pyproject.toml").open("rb") as file:
        version = tomllib.load(file)["project"]["version"]
    if not isinstance(version, str):
        raise SystemExit("pyproject.toml [project].version must be a string")
    return version


def platform_label() -> str:
    machine = platform.machine().lower()
    if sys.platform == "darwin" and machine in {"arm64", "aarch64"}:
        return MACOS_LABEL
    system = {"linux": "linux", "win32": "windows"}.get(sys.platform)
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


def download_with_system_curl(url: str, destination: Path) -> None:
    """Download over HTTPS with the system curl, which still verifies the certificate.

    Used only when Python itself cannot verify one (its trust store is not the system's).
    The URL comes from the pinned file; it is passed as one argument, never through a shell.
    """
    curl = shutil.which("curl")
    if curl is None:
        raise OSError("curl is not installed")
    command = [
        curl,
        "--fail",
        "--silent",
        "--show-error",
        "--location",
        "--proto",
        "=https",
        "--proto-redir",
        "=https",
        "--max-time",
        "600",
        "--output",
        str(destination),
        url,
    ]
    try:
        subprocess.run(command, check=True)
    except subprocess.CalledProcessError as error:
        raise OSError(f"curl failed with exit code {error.returncode}") from error


def download_file(url: str, destination: Path) -> None:
    """Download a file; if Python cannot verify the certificate, ask the system curl."""
    try:
        with urllib.request.urlopen(url, timeout=60) as response:
            with destination.open("wb") as handle:
                shutil.copyfileobj(response, handle)
    except urllib.error.URLError as error:
        if not isinstance(error.reason, ssl.SSLCertVerificationError):
            raise
        print(f"Python could not verify the certificate of {url}: {error.reason}")
        print("Trying the system curl, which uses the operating system's trust store.")
        download_with_system_curl(url, destination)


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
            download_file(pin.url, partial)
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
        "Tcl library": r"(lib)?tcl[89][\d.]*t?\.(so|dll|dylib)",
        "Tk library": r"(lib)?(tcl9)?tk[89][\d.]*t?\.(so|dll|dylib)",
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
    if label == MACOS_LABEL:
        return package_macos(executable, out_dir)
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


# --- macOS (ADR 008, F005) -----------------------------------------------------------------


@dataclass(frozen=True)
class MacSource:
    """One source archive compiled into the macOS FFmpeg."""

    name: str
    pin: FfmpegPin
    directory: str


def macos_sources() -> tuple[MacSource, ...]:
    """The pinned sources, in the order they are compiled."""
    with FFMPEG_PINS.open("rb") as file:
        table = tomllib.load(file)["macos-source"]
    sources: list[MacSource] = []
    for name in MACOS_SOURCE_NAMES:
        asset = str(table[name]["asset"])
        pin = FfmpegPin(str(table[name]["url"]), asset, str(table[name]["sha256"]))
        sources.append(MacSource(name, pin, re.sub(r"\.tar\.(gz|xz)$", "", asset)))
    return tuple(sources)


def fetch_macos_sources(download_dir: Path) -> list[Path]:
    """Download the three sources, keeping each one only when its SHA256 matches."""
    return [fetch_ffmpeg(download_dir, source.pin) for source in macos_sources()]


def extract_source(archive: Path, destination: Path, directory: str) -> Path:
    """Extract a verified source archive and return its one top-level folder.

    The 'data' filter refuses absolute paths, links that leave the folder and device files.
    """
    destination.mkdir(parents=True, exist_ok=True)
    try:
        with tarfile.open(archive) as tar_file:
            tar_file.extractall(destination, filter="data")
    except (EOFError, tarfile.ReadError, gzip.BadGzipFile, zlib.error, lzma.LZMAError) as error:
        raise SystemExit(f"{archive.name} is truncated or corrupt: {error}") from error
    tree = destination / directory
    if not (tree / "configure").is_file():
        raise SystemExit(f"{archive.name} does not contain {directory}/configure")
    return tree


def macos_configure_options(name: str, prefix: Path) -> list[str]:
    """The options to configure one source; nothing here comes from the user."""
    if name == "lame":
        return [
            f"--prefix={prefix}",
            "--disable-shared",
            "--enable-static",
            "--disable-frontend",
            # Without it LAME 4.1 stops at 'libmpg123 not found': only the encoder is needed.
            "--disable-decoder",
        ]
    if name == "opus":
        return [
            f"--prefix={prefix}",
            "--disable-shared",
            "--enable-static",
            "--disable-doc",
            "--disable-extra-programs",
        ]
    minimum = ".".join(str(part) for part in MACOS_MINIMUM_SYSTEM[:2])
    return [
        f"--prefix={prefix}",
        "--pkg-config-flags=--static",
        f"--extra-cflags=-I{prefix}/include -mmacosx-version-min={minimum}",
        f"--extra-ldflags=-L{prefix}/lib -mmacosx-version-min={minimum}",
        # LGPL only: the build must fail rather than turn on a GPL or nonfree part.
        "--disable-gpl",
        "--disable-nonfree",
        "--disable-version3",
        "--disable-autodetect",
        "--enable-static",
        "--disable-shared",
        "--disable-ffplay",
        "--disable-doc",
        "--disable-debug",
        "--enable-zlib",
        "--enable-libmp3lame",
        "--enable-libopus",
        # HTTPS through the system. configure drops it silently when it cannot use it, so
        # check_ffmpeg_features asks the finished program.
        "--enable-securetransport",
    ]


def compile_ffmpeg(download_dir: Path, work_dir: Path, out_dir: Path) -> list[Path]:
    """Compile LAME, Opus and FFmpeg from the verified sources; keep ffmpeg and ffprobe."""
    if platform_label() != MACOS_LABEL:
        raise SystemExit(f"compile-ffmpeg runs only on {MACOS_LABEL}, not on {sys.platform}")
    sources = macos_sources()
    # Nothing is extracted before every archive matches its pinned hash.
    for source in sources:
        verify_ffmpeg_archive(download_dir / source.pin.asset, source.pin.sha256)
    missing = [tool for tool in ("make", "pkg-config") if shutil.which(tool) is None]
    if missing:
        raise SystemExit(
            f"Compiling FFmpeg needs {', '.join(missing)} on PATH. make comes with the Xcode "
            "command line tools; pkg-config does not and is installed apart "
            "(for example 'brew install pkgconf')."
        )
    shutil.rmtree(work_dir, ignore_errors=True)
    prefix = work_dir / "prefix"
    environment = {
        **os.environ,
        "MACOSX_DEPLOYMENT_TARGET": ".".join(str(part) for part in MACOS_MINIMUM_SYSTEM[:2]),
        "PKG_CONFIG_PATH": str(prefix / "lib" / "pkgconfig"),
    }
    jobs = str(os.cpu_count() or 2)
    for source in sources:
        tree = extract_source(download_dir / source.pin.asset, work_dir / "src", source.directory)
        print(f"Compiling {source.directory}")
        options = macos_configure_options(source.name, prefix)
        for command in (
            [str(tree / "configure"), *options],
            ["make", "-j", jobs],
            ["make", "install"],
        ):
            subprocess.run(command, check=True, cwd=tree, env=environment)

    shutil.rmtree(out_dir, ignore_errors=True)
    installed: list[Path] = []
    for program in MACOS_FFMPEG_PROGRAMS:
        target = out_dir / "bin" / program
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(prefix / "bin" / program, target)
        target.chmod(0o755)
        installed.append(target)
    check_macos_ffmpeg(out_dir)
    return installed


def check_ffmpeg_license(version_output: str, license_output: str) -> None:
    """Fail unless the program says it is LGPL and was configured without GPL or nonfree."""
    configuration = next(
        (
            line.strip()
            for line in version_output.splitlines()
            if line.strip().startswith("configuration:")
        ),
        "",
    )
    if not configuration:
        raise SystemExit("ffmpeg -version does not show its configuration")
    forbidden = [
        option
        for option in ("--enable-gpl", "--enable-nonfree", "--enable-version3")
        if option in configuration.split()
    ]
    if forbidden:
        raise SystemExit(f"FFmpeg was configured with {', '.join(forbidden)}; only LGPL is allowed")
    # The text breaks its lines anywhere, so compare it with the white space collapsed.
    if "GNU Lesser General Public License" not in " ".join(license_output.split()):
        raise SystemExit("FFmpeg does not report the GNU Lesser General Public License")


def check_ffmpeg_features(protocols: str, encoders: str) -> None:
    """The MP3 and Opus encoders, and HTTPS, which configure may have dropped silently."""
    protocol_lines = {line.strip() for line in protocols.partition("Output:")[0].splitlines()}
    missing = [name for name in ("https",) if name not in protocol_lines]
    encoder_names = {line.split()[1] for line in encoders.splitlines() if len(line.split()) > 1}
    missing += [name for name in ("libmp3lame", "libopus") if name not in encoder_names]
    if missing:
        raise SystemExit(f"The compiled FFmpeg lacks: {', '.join(missing)}")


@dataclass(frozen=True)
class MachO:
    """What the header of a Mach-O program or library says."""

    architecture: str
    minimum_system: tuple[int, int, int] | None
    libraries: tuple[str, ...]


def read_macho(path: Path) -> MachO | None:
    """Read a thin 64-bit little-endian Mach-O file; None when the file is something else."""
    try:
        with path.open("rb") as handle:
            start = handle.read(8)
            if start[:4] in MACHO_FAT_MAGICS and 1 <= int.from_bytes(start[4:], "big") < 20:
                return MachO("universal", None, ())
            if start[:4] != MACHO_MAGIC_64_LITTLE_ENDIAN:
                return None
            header = start + handle.read(24)
            _, cpu_type, _, _, count, size, _, _ = struct.unpack("<8I", header)
            commands = handle.read(size)
    except (OSError, struct.error) as error:
        raise SystemExit(f"Cannot read the Mach-O header of {path}: {error}") from error
    if len(commands) != size:
        raise SystemExit(f"{path} is a truncated Mach-O file")

    minimum: tuple[int, int, int] | None = None
    libraries: list[str] = []
    offset = 0
    for _ in range(count):
        if offset + 8 > size:
            raise SystemExit(f"{path} has a corrupt Mach-O header")
        command, length = struct.unpack_from("<II", commands, offset)
        if length < 8 or offset + length > size:
            raise SystemExit(f"{path} has a corrupt Mach-O header")
        encoded: int | None = None
        if command == MACHO_LC_BUILD_VERSION:
            platform_id, encoded = struct.unpack_from("<2I", commands, offset + 8)
            if platform_id != MACHO_PLATFORM_MACOS:
                encoded = None
        elif command == MACHO_LC_VERSION_MIN_MACOSX:
            (encoded,) = struct.unpack_from("<I", commands, offset + 8)
        elif command in MACHO_DYLIB_COMMANDS:
            (name_offset,) = struct.unpack_from("<I", commands, offset + 8)
            name = commands[offset + name_offset : offset + length].split(b"\0", 1)[0]
            libraries.append(name.decode("utf-8", errors="replace"))
        if encoded is not None:
            # xxxx.yy.zz in 16, 8 and 8 bits.
            version = (encoded >> 16, (encoded >> 8) & 0xFF, encoded & 0xFF)
            minimum = version if minimum is None else max(minimum, version)
        offset += length
    return MachO(MACHO_CPU_TYPES.get(cpu_type, f"cpu {cpu_type:#x}"), minimum, tuple(libraries))


def macho_problems(path: Path, macho: MachO, *, system_libraries_only: bool) -> list[str]:
    """Why a Mach-O file does not fit macOS arm64 12 or later (FR-001, FR-006)."""
    problems: list[str] = []
    if macho.architecture != "arm64":
        problems.append(f"{path}: architecture {macho.architecture}, expected arm64")
    elif macho.minimum_system is None:
        # A file that does not say which macOS it needs cannot be shown to run on macOS 12.
        problems.append(f"{path}: does not declare a minimum macOS version")
    if macho.minimum_system is not None and macho.minimum_system > MACOS_MINIMUM_SYSTEM:
        needed = ".".join(str(part) for part in macho.minimum_system)
        problems.append(f"{path}: needs macOS {needed}, newer than 12.0")
    if system_libraries_only:
        problems += [
            f"{path}: links to {library}, outside /usr/lib and /System/Library"
            for library in macho.libraries
            if not library.startswith(MACOS_SYSTEM_PREFIXES)
        ]
    return problems


def check_macho_files(root: Path, strict_programs: set[Path]) -> int:
    """Check every Mach-O file below root; the strict programs may link to the system only."""
    problems: list[str] = []
    checked = 0
    for path in sorted(root.rglob("*")):
        if path.is_symlink() or not path.is_file():
            continue
        macho = read_macho(path)
        if macho is None:
            continue
        checked += 1
        problems += macho_problems(
            path.relative_to(root), macho, system_libraries_only=path in strict_programs
        )
    if checked == 0:
        raise SystemExit(f"No Mach-O file found below {root}")
    if problems:
        details = "\n  ".join(problems)
        raise SystemExit(f"Files that do not fit macOS arm64 12:\n  {details}")
    print(f"Mach-O check: {checked} files are arm64 and need at most macOS 12: OK")
    return checked


def run_ffmpeg_program(program: Path, *arguments: str) -> str:
    result = subprocess.run(
        [str(program), *arguments],
        capture_output=True,
        text=True,
        errors="replace",
        stdin=subprocess.DEVNULL,
        timeout=SMOKE_TIMEOUT_SECONDS,
        check=False,
    )
    if result.returncode != 0:
        raise SystemExit(f"{program.name} {' '.join(arguments)} failed: {result.stderr.strip()}")
    return result.stdout + result.stderr


def check_macos_ffmpeg(directory: Path) -> None:
    """The compiled programs: LGPL, with MP3, Opus and HTTPS, arm64, system libraries only."""
    programs = {directory / "bin" / name for name in MACOS_FFMPEG_PROGRAMS}
    for program in sorted(programs):
        if not program.is_file():
            raise SystemExit(f"{program} was not produced")
    check_macho_files(directory, programs)
    ffmpeg = directory / "bin" / "ffmpeg"
    check_ffmpeg_license(
        run_ffmpeg_program(ffmpeg, "-version"), run_ffmpeg_program(ffmpeg, "-hide_banner", "-L")
    )
    check_ffmpeg_features(
        run_ffmpeg_program(ffmpeg, "-hide_banner", "-protocols"),
        run_ffmpeg_program(ffmpeg, "-hide_banner", "-encoders"),
    )
    print("FFmpeg for macOS: LGPL, MP3, Opus and HTTPS present: OK")


def macos_bundle_spec(spec: str, version: str) -> str:
    """Give the generated spec's BUNDLE its version and Info.plist entries.

    They are set here, before signing: editing Info.plist afterwards breaks the signature.
    """
    head, marker, tail = spec.partition("app = BUNDLE(")
    closing = tail.find("\n)")
    if not marker or closing < 0 or "BUNDLE(" in tail:
        raise SystemExit("Unexpected PyInstaller spec layout: no single BUNDLE")
    info = {
        "CFBundleVersion": version,
        "LSMinimumSystemVersion": ".".join(str(part) for part in MACOS_MINIMUM_SYSTEM[:2]),
        "NSHighResolutionCapable": True,
    }
    extra = f"\n    version={version!r},\n    info_plist={info!r},"
    return head + marker + tail[:closing] + extra + tail[closing:]


def check_macos_bundle(app: Path, expected: Iterable[str]) -> None:
    """Require every bundled program, the solver scripts and Tk inside the application."""
    contents = app / "Contents"
    frameworks = contents / "Frameworks"
    resources = contents / "Resources"
    missing = [
        name
        for name in expected
        if not (frameworks / name).is_file() or not os.access(frameworks / name, os.X_OK)
    ]
    if missing:
        raise SystemExit(f"Programs missing from the application: {', '.join(missing)}")
    names = [
        path.relative_to(frameworks).as_posix() for path in frameworks.rglob("*") if path.is_file()
    ]

    def present(name: str) -> bool:
        return any((folder / name).is_file() for folder in (frameworks, resources))

    check_solver_scripts(name for name in SOLVER_SCRIPTS if present(name))
    check_tk_bundle(
        names, [name for name in ("_tcl_data/init.tcl", "_tk_data/tk.tcl") if present(name)]
    )
    count = len(list(expected))
    print(f"Bundled files: {count} programs, solver scripts and Tcl/Tk in {app.name}: OK")


def check_macos_signature(app: Path) -> None:
    """The ad-hoc signature must verify, even though nobody vouches for it (ADR 008)."""
    result = subprocess.run(
        ["codesign", "--verify", "--deep", "--strict", str(app)],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise SystemExit(f"codesign --verify failed for {app}: {result.stderr.strip()}")
    print(f"codesign --verify --deep --strict {app.name}: OK")


def check_macos_app(app: Path) -> None:
    """The checks of F005 FR-009 that only make sense on the finished application."""
    if not (app / "Contents" / "MacOS" / "dubilant").is_file():
        raise SystemExit(f"{app} is not a dubilant application")
    check_macos_signature(app)
    strict = {
        app / "Contents" / "Frameworks" / "ffmpeg" / "bin" / name for name in MACOS_FFMPEG_PROGRAMS
    }
    check_macho_files(app, strict)


def build_macos_app(dist_dir: Path, work_dir: Path, secretstorage: str, ffmpeg_dir: Path) -> Path:
    """Build dubilant.app (one folder, windowed) with the FFmpeg compiled by compile-ffmpeg."""
    programs = [ffmpeg_dir / "bin" / name for name in MACOS_FFMPEG_PROGRAMS]
    missing = [program for program in programs if not program.is_file()]
    if missing:
        raise SystemExit(f"{missing[0]} not found; run 'packaging/build.py compile-ffmpeg' first")
    check_macos_ffmpeg(ffmpeg_dir)
    deno = find_deno()
    spec_command = [
        sys.executable,
        "-m",
        "PyInstaller.utils.cliutils.makespec",
        "--onedir",
        "--windowed",
        "--name",
        "dubilant",
        "--osx-bundle-identifier",
        MACOS_BUNDLE_IDENTIFIER,
        "--target-architecture",
        "arm64",
        "--copy-metadata",
        "dubilant",
        *(
            option
            for program in programs
            for option in ("--add-binary", f"{program}{os.pathsep}ffmpeg/bin")
        ),
        "--add-binary",
        f"{deno}{os.pathsep}deno",
        "--specpath",
        str(work_dir),
        str(ENTRY_SCRIPT),
    ]
    subprocess.run(spec_command, check=True, cwd=ROOT)
    spec = work_dir / "dubilant.spec"
    spec.write_text(macos_bundle_spec(spec.read_text(encoding="utf-8"), project_version()))
    # PyInstaller only warns when it cannot sign or verify; here either one stops the build.
    environment = {
        **os.environ,
        "PYINSTALLER_STRICT_BUNDLE_CODESIGN_ERROR": "1",
        "PYINSTALLER_VERIFY_BUNDLE_SIGNATURE": "1",
    }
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
    subprocess.run(command, check=True, cwd=ROOT, env=environment)

    app = dist_dir / MACOS_APP
    if not app.is_dir():
        raise SystemExit(f"PyInstaller did not produce {app}")
    # The folder that PyInstaller leaves next to the application is not part of it.
    shutil.rmtree(dist_dir / "dubilant", ignore_errors=True)
    check_secretstorage(work_dir, secretstorage)
    check_macos_bundle(app, ["ffmpeg/bin/ffmpeg", "ffmpeg/bin/ffprobe", f"deno/{deno.name}"])
    check_macos_app(app)
    return app


def run_ditto(*arguments: str | Path) -> None:
    subprocess.run(["ditto", *map(str, arguments)], check=True)


def package_macos(app: Path, out_dir: Path) -> Path:
    """One zip with a folder that holds the application and the license files.

    ditto keeps the symbolic links and permissions that Python's zipfile would lose.
    """
    stem = f"dubilant-{project_version()}-{MACOS_LABEL}"
    out_dir.mkdir(parents=True, exist_ok=True)
    archive = out_dir / f"{stem}.zip"
    archive.unlink(missing_ok=True)
    with tempfile.TemporaryDirectory() as temporary:
        folder = Path(temporary) / stem
        folder.mkdir()
        run_ditto(app, folder / MACOS_APP)
        files = (
            (ROOT / "LICENSE", "LICENSE"),
            (ROOT / "README.md", "README.md"),
            *(
                (ROOT / "packaging" / source, name)
                for source, name in (*NOTICE_FILES, *MACOS_NOTICE_FILES)
            ),
        )
        for source, name in files:
            target = folder / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            target.chmod(0o644)
        run_ditto("-c", "-k", "--keepParent", folder, archive)
    print(f"Created {archive}")
    return archive


def smoke_macos(path: Path) -> None:
    """Smoke-test the application, taken out of the final zip when given the zip."""
    if path.suffix != ".zip":
        check_macos_app(path)
        smoke(path / "Contents" / "MacOS" / "dubilant")
        return
    with tempfile.TemporaryDirectory() as temporary:
        run_ditto("-x", "-k", path, temporary)
        apps = sorted(Path(temporary).glob(f"*/{MACOS_APP}"))
        if len(apps) != 1:
            raise SystemExit(f"{path.name} must hold exactly one folder with {MACOS_APP}")
        check_macos_app(apps[0])
        smoke(apps[0] / "Contents" / "MacOS" / "dubilant")


def package_ffmpeg_source(download_dir: Path, out_dir: Path) -> Path:
    """The corresponding source of the compiled programs, for the release (LGPL)."""
    sources = macos_sources()
    for source in sources:
        verify_ffmpeg_archive(download_dir / source.pin.asset, source.pin.sha256)
    stem = f"dubilant-{project_version()}-macos-ffmpeg-source"
    out_dir.mkdir(parents=True, exist_ok=True)
    archive = out_dir / f"{stem}.tar"
    members = [
        *((download_dir / source.pin.asset, source.pin.asset) for source in sources),
        (ROOT / "packaging" / "build.py", "packaging/build.py"),
        (ROOT / "packaging" / "ffmpeg.toml", "packaging/ffmpeg.toml"),
    ]
    with tarfile.open(archive, "w") as tar_file:
        for source_path, name in members:
            info = tar_file.gettarinfo(str(source_path), arcname=f"{stem}/{name}")
            info.uid = info.gid = 0
            info.uname = info.gname = ""
            info.mode = 0o644
            with source_path.open("rb") as handle:
                tar_file.addfile(info, handle)
        text = MACOS_SOURCE_ARCHIVE_BUILD_TEXT.encode("utf-8")
        info = tarfile.TarInfo(f"{stem}/BUILD.txt")
        info.size = len(text)
        info.mode = 0o644
        tar_file.addfile(info, io.BytesIO(text))
    print(f"Created {archive}")
    return archive


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    fetch_parser = commands.add_parser(
        "fetch-ffmpeg",
        help="Download and verify the pinned FFmpeg archive, or on macOS its sources "
        "(uses the network)",
    )
    fetch_parser.add_argument("--download-dir", type=Path, default=FFMPEG_DOWNLOAD_DIR)

    compile_parser = commands.add_parser(
        "compile-ffmpeg", help="macOS: compile LAME, Opus and FFmpeg from the fetched sources"
    )
    compile_parser.add_argument("--download-dir", type=Path, default=FFMPEG_DOWNLOAD_DIR)
    compile_parser.add_argument("--work-dir", type=Path, default=ROOT / "build" / "ffmpeg-source")
    compile_parser.add_argument("--out-dir", type=Path, default=MACOS_FFMPEG_DIR)

    source_parser = commands.add_parser(
        "package-ffmpeg-source", help="macOS: archive the sources of the compiled programs"
    )
    source_parser.add_argument("--download-dir", type=Path, default=FFMPEG_DOWNLOAD_DIR)
    source_parser.add_argument("--out-dir", type=Path, default=ROOT / "release")

    build_parser = commands.add_parser(
        "build", help="Build the onefile executable (on macOS, dubilant.app)"
    )
    build_parser.add_argument("--macos-ffmpeg-dir", type=Path, default=MACOS_FFMPEG_DIR)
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
    smoke_parser.add_argument(
        "executable", type=Path, help="On macOS, dubilant.app or the final .zip"
    )

    glibc_parser = commands.add_parser(
        "glibc", help="Check the Linux executable and bundled libraries against a glibc ceiling"
    )
    glibc_parser.add_argument("executable", type=Path)
    glibc_parser.add_argument("--work-dir", type=Path, default=ROOT / "build")
    glibc_parser.add_argument("--max", default="2.35", dest="maximum")

    package_parser = commands.add_parser("package", help="Create the release archive")
    package_parser.add_argument("executable", type=Path, help="On macOS, dubilant.app")
    package_parser.add_argument("--out-dir", type=Path, default=ROOT / "release")

    arguments = parser.parse_args()
    on_macos = platform_label() == MACOS_LABEL if arguments.command != "glibc" else False
    if arguments.command == "fetch-ffmpeg" and on_macos:
        fetch_macos_sources(arguments.download_dir.resolve())
    elif arguments.command == "fetch-ffmpeg":
        fetch_ffmpeg(arguments.download_dir.resolve(), ffmpeg_pin(platform_label()))
    elif arguments.command == "compile-ffmpeg":
        compile_ffmpeg(
            arguments.download_dir.resolve(),
            arguments.work_dir.resolve(),
            arguments.out_dir.resolve(),
        )
    elif arguments.command == "package-ffmpeg-source":
        package_ffmpeg_source(arguments.download_dir.resolve(), arguments.out_dir.resolve())
    elif arguments.command == "build" and on_macos:
        build_macos_app(
            arguments.dist_dir.resolve(),
            arguments.work_dir.resolve(),
            arguments.secretstorage,
            arguments.macos_ffmpeg_dir.resolve(),
        )
    elif arguments.command == "build":
        build(
            arguments.dist_dir.resolve(),
            arguments.work_dir.resolve(),
            arguments.secretstorage,
            arguments.ffmpeg_download_dir.resolve(),
        )
    elif arguments.command == "smoke" and on_macos:
        smoke_macos(arguments.executable.resolve())
    elif arguments.command == "smoke":
        smoke(arguments.executable.resolve())
    elif arguments.command == "glibc":
        check_glibc(arguments.executable.resolve(), arguments.work_dir.resolve(), arguments.maximum)
    else:
        package(arguments.executable.resolve(), arguments.out_dir.resolve())


if __name__ == "__main__":
    main()
