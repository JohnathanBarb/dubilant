"""Build, smoke-test and package the standalone dubilant executable.

Run it with the build dependency group installed, for example:

    uv run --group build python packaging/build.py build --dist-dir dist --work-dir build
    uv run --group build python packaging/build.py smoke dist/dubilant
    uv run --group build python packaging/build.py package dist/dubilant --out-dir release
    uv run --group build python packaging/build.py glibc dist/dubilant --max 2.35

The script never invokes a shell and never touches the network.
"""

import argparse
import ast
import os
import platform
import re
import subprocess
import sys
import tarfile
import tomllib
import zipfile
from collections.abc import Mapping
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENTRY_SCRIPT = ROOT / "packaging" / "pyinstaller_entry.py"
SMOKE_TIMEOUT_SECONDS = 120
EXPECTED_COMMANDS = ("inspect", "formats", "download", "browsers")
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


def build(dist_dir: Path, work_dir: Path, secretstorage: str) -> Path:
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--name",
        "dubilant",
        "--copy-metadata",
        "dubilant",
        "--distpath",
        str(dist_dir),
        "--workpath",
        str(work_dir),
        "--specpath",
        str(work_dir),
        str(ENTRY_SCRIPT),
    ]
    subprocess.run(command, check=True, cwd=ROOT)

    executable = dist_dir / ("dubilant.exe" if sys.platform == "win32" else "dubilant")
    if not executable.is_file():
        raise SystemExit(f"PyInstaller did not produce {executable}")
    check_secretstorage(work_dir, secretstorage)
    return executable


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
        if isinstance(entry, tuple) and len(entry) == 3 and entry[2] == "BINARY"
    }
    offenders: list[str] = []
    checked = 0
    for binary in sorted({executable, *libraries}):
        if not binary.is_file():
            continue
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


def run_executable(executable: Path, *args: str) -> subprocess.CompletedProcess[str]:
    environment = smoke_environment(os.environ)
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
        (ROOT / "LICENSE", f"{stem}/LICENSE", 0o644),
        (ROOT / "README.md", f"{stem}/README.md", 0o644),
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

    build_parser = commands.add_parser("build", help="Build the onefile executable")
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
    if arguments.command == "build":
        build(arguments.dist_dir.resolve(), arguments.work_dir.resolve(), arguments.secretstorage)
    elif arguments.command == "smoke":
        smoke(arguments.executable.resolve())
    elif arguments.command == "glibc":
        check_glibc(arguments.executable.resolve(), arguments.work_dir.resolve(), arguments.maximum)
    else:
        package(arguments.executable.resolve(), arguments.out_dir.resolve())


if __name__ == "__main__":
    main()
