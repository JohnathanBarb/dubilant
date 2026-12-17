"""Tests for the pure helpers of ``packaging/build.py`` (no binary is built)."""

import hashlib
import importlib.util
import io
import os
import runpy
import ssl
import subprocess
import sys
import tarfile
import tomllib
import urllib.error
import zipfile
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from dubilant.presentation import cli
from dubilant.presentation.gui import app as gui_app

ROOT = Path(__file__).resolve().parents[1]


def load_build_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "dubilant_packaging_build", ROOT / "packaging" / "build.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build = load_build_module()


def test_smoke_environment_drops_variables_that_force_terminal_output() -> None:
    base = {
        "PATH": "/usr/bin",
        "HOME": "/home/runner",
        "GITHUB_ACTIONS": "true",
        "FORCE_COLOR": "1",
        "PY_COLORS": "1",
        "CLICOLOR_FORCE": "1",
        "TTY_COMPATIBLE": "1",
        "TTY_INTERACTIVE": "1",
        "LINES": "50",
    }

    environment = build.smoke_environment(base)

    for name in ("GITHUB_ACTIONS", "FORCE_COLOR", "PY_COLORS", "CLICOLOR_FORCE"):
        assert name not in environment
    for name in build.SMOKE_UNSET_VARIABLES:
        assert name not in environment
    assert environment["PATH"] == "/usr/bin"
    assert environment["HOME"] == "/home/runner"


def test_smoke_environment_forces_plain_deterministic_output() -> None:
    environment = build.smoke_environment(
        {"NO_COLOR": "", "COLUMNS": "40", "TERM": "xterm-256color"}
    )

    assert environment["NO_COLOR"] == "1"
    assert environment["COLUMNS"] == "200"
    assert environment["TERM"] == "dumb"
    assert environment["PYTHONIOENCODING"] == "utf-8"
    assert environment["_TYPER_FORCE_DISABLE_TERMINAL"] == "1"


def test_smoke_environment_does_not_modify_its_input() -> None:
    base = {"GITHUB_ACTIONS": "true", "PATH": "/usr/bin"}

    build.smoke_environment(base)

    assert base == {"GITHUB_ACTIONS": "true", "PATH": "/usr/bin"}


def test_strip_ansi_restores_the_usage_line_of_colored_help() -> None:
    colored = (
        "\x1b[1m \x1b[0m\x1b[1mUsage: \x1b[0m\x1b[1mdubilant [OPTIONS] COMMAND\x1b[0m\n"
        "\x1b[36m--help\x1b[0m"
    )

    assert "Usage: dubilant" in build.strip_ansi(colored)
    assert "--help" in build.strip_ansi(colored)
    assert "\x1b" not in build.strip_ansi(colored)


def test_run_executable_passes_the_plain_environment_to_the_subprocess(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("FORCE_COLOR", "1")
    monkeypatch.setenv("PY_COLORS", "1")
    captured: dict[str, Any] = {}

    def fake_run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        captured["command"] = command
        captured["env"] = kwargs["env"]
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(build.subprocess, "run", fake_run)

    executable = Path("fake") / "dubilant"

    build.run_executable(executable, "--help")

    assert captured["command"] == [str(executable), "--help"]
    for name in ("GITHUB_ACTIONS", "FORCE_COLOR", "PY_COLORS"):
        assert name not in captured["env"]
    assert captured["env"]["NO_COLOR"] == "1"


LINUX_ASSET = "ffmpeg-x-linux64-lgpl-shared.tar.xz"
WINDOWS_ASSET = "ffmpeg-x-win64-lgpl-shared.zip"


def linux_members(root: str = "ffmpeg-x-linux64-lgpl-shared") -> list[str]:
    libraries = [f"{root}/lib/lib{name}.so.7.1.100" for name in build.FFMPEG_LIBRARIES]
    return [f"{root}/bin/ffmpeg", f"{root}/bin/ffprobe", *libraries]


def windows_members(root: str = "ffmpeg-x-win64-lgpl-shared") -> list[str]:
    libraries = [f"{root}/bin/{name}-7.dll" for name in build.FFMPEG_LIBRARIES]
    return [f"{root}/bin/ffmpeg.exe", f"{root}/bin/ffprobe.exe", *libraries]


def test_ffmpeg_members_selects_only_programs_and_libraries_on_linux() -> None:
    extra = [
        "ffmpeg-x-linux64-lgpl-shared/bin/ffplay",
        "ffmpeg-x-linux64-lgpl-shared/lib/libavcodec.so",
        "ffmpeg-x-linux64-lgpl-shared/lib/libavcodec.so.7",
        "ffmpeg-x-linux64-lgpl-shared/include/libavcodec/avcodec.h",
        "../bin/ffmpeg",
    ]

    members = build.ffmpeg_members(linux_members() + extra, LINUX_ASSET, "linux-x86_64")

    assert set(members) == set(linux_members())
    assert members["ffmpeg-x-linux64-lgpl-shared/bin/ffmpeg"] == "bin/ffmpeg"
    assert members["ffmpeg-x-linux64-lgpl-shared/lib/libavcodec.so.7.1.100"] == (
        "lib/libavcodec.so.7"
    )


def test_ffmpeg_members_selects_only_programs_and_libraries_on_windows() -> None:
    extra = ["ffmpeg-x-win64-lgpl-shared/bin/ffplay.exe"]

    members = build.ffmpeg_members(windows_members() + extra, WINDOWS_ASSET, "windows-x86_64")

    assert set(members) == set(windows_members())
    assert members["ffmpeg-x-win64-lgpl-shared/bin/avcodec-7.dll"] == "bin/avcodec-7.dll"


def test_ffmpeg_members_fails_when_a_program_is_missing() -> None:
    names = [name for name in linux_members() if not name.endswith("/ffprobe")]

    with pytest.raises(SystemExit, match="Unexpected content"):
        build.ffmpeg_members(names, LINUX_ASSET, "linux-x86_64")


def test_extract_ffmpeg_writes_only_the_selected_linux_files(tmp_path: Path) -> None:
    archive = tmp_path / LINUX_ASSET
    with tarfile.open(archive, "w:xz") as tar_file:
        for name in [*linux_members(), "../escape"]:
            info = tarfile.TarInfo(name)
            info.size = 4
            tar_file.addfile(info, io.BytesIO(b"data"))

    extracted = build.extract_ffmpeg(archive, tmp_path / "out", "linux-x86_64")

    assert {build.bundle_path(file) for file in extracted} >= {
        "ffmpeg/bin/ffmpeg",
        "ffmpeg/bin/ffprobe",
        "ffmpeg/lib/libavcodec.so.7",
    }
    assert len(extracted) == 2 + len(build.FFMPEG_LIBRARIES)
    assert all(file.is_relative_to(tmp_path / "out") for file in extracted)
    assert not (tmp_path / "escape").exists()


def test_extract_ffmpeg_reads_the_windows_zip(tmp_path: Path) -> None:
    archive = tmp_path / WINDOWS_ASSET
    with zipfile.ZipFile(archive, "w") as zip_file:
        for name in windows_members():
            zip_file.writestr(name, b"data")

    extracted = build.extract_ffmpeg(archive, tmp_path / "out", "windows-x86_64")

    assert len(extracted) == 2 + len(build.FFMPEG_LIBRARIES)
    assert all(build.bundle_path(file).startswith("ffmpeg/bin/") for file in extracted)


def test_verify_ffmpeg_archive_rejects_a_wrong_hash_and_a_missing_file(tmp_path: Path) -> None:
    archive = tmp_path / "ffmpeg.tar.xz"
    with pytest.raises(SystemExit, match="fetch-ffmpeg"):
        build.verify_ffmpeg_archive(archive, "0" * 64)

    archive.write_bytes(b"tampered")
    with pytest.raises(SystemExit, match="SHA256 mismatch"):
        build.verify_ffmpeg_archive(archive, "0" * 64)

    build.verify_ffmpeg_archive(archive, hashlib.sha256(b"tampered").hexdigest())


def test_fetch_ffmpeg_never_keeps_a_download_with_the_wrong_hash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    attempts: list[str] = []

    def fake_urlopen(url: str, timeout: int) -> io.BytesIO:
        attempts.append(url)
        return io.BytesIO(b"not the pinned archive")

    monkeypatch.setattr(build.urllib.request, "urlopen", fake_urlopen)
    pin = build.FfmpegPin("https://example.invalid/a.zip", "a.zip", "0" * 64)

    with pytest.raises(SystemExit, match="Could not download"):
        build.fetch_ffmpeg(tmp_path, pin)

    assert len(attempts) == build.FFMPEG_DOWNLOAD_ATTEMPTS
    assert list(tmp_path.iterdir()) == []


def test_fetch_ffmpeg_replaces_a_bad_cache_and_then_reuses_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    attempts: list[str] = []

    def fake_urlopen(url: str, timeout: int) -> io.BytesIO:
        attempts.append(url)
        return io.BytesIO(b"good")

    monkeypatch.setattr(build.urllib.request, "urlopen", fake_urlopen)
    pin = build.FfmpegPin(
        "https://example.invalid/a.zip", "a.zip", hashlib.sha256(b"good").hexdigest()
    )
    (tmp_path / "a.zip").write_bytes(b"corrupted")

    assert build.fetch_ffmpeg(tmp_path, pin).read_bytes() == b"good"
    assert build.fetch_ffmpeg(tmp_path, pin).read_bytes() == b"good"
    assert len(attempts) == 1


def certificate_error() -> urllib.error.URLError:
    return urllib.error.URLError(
        ssl.SSLCertVerificationError("unable to get local issuer certificate")
    )


def test_fetch_ffmpeg_asks_the_system_curl_only_when_python_cannot_verify_a_certificate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    commands: list[list[str]] = []

    def failing_urlopen(url: str, timeout: int) -> io.BytesIO:
        raise certificate_error()

    def fake_run(command: list[str], check: bool) -> None:
        commands.append(command)
        Path(command[command.index("--output") + 1]).write_bytes(b"good")

    monkeypatch.setattr(build.urllib.request, "urlopen", failing_urlopen)
    monkeypatch.setattr(build.shutil, "which", lambda name: "/usr/bin/curl")
    monkeypatch.setattr(build.subprocess, "run", fake_run)
    url = "https://example.invalid/a.zip"
    pin = build.FfmpegPin(url, "a.zip", hashlib.sha256(b"good").hexdigest())

    assert build.fetch_ffmpeg(tmp_path, pin).read_bytes() == b"good"

    assert len(commands) == 1
    command = commands[0]
    assert command[0] == "/usr/bin/curl" and command[-1] == url
    # The certificate is still verified, only HTTPS is allowed, and the hash is still checked.
    assert "--insecure" not in command and "-k" not in command
    assert command[command.index("--proto") + 1] == "=https"
    assert command[command.index("--proto-redir") + 1] == "=https"


def test_fetch_ffmpeg_keeps_rejecting_a_wrong_hash_from_the_system_curl(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def failing_urlopen(url: str, timeout: int) -> io.BytesIO:
        raise certificate_error()

    def fake_run(command: list[str], check: bool) -> None:
        Path(command[command.index("--output") + 1]).write_bytes(b"not the pinned archive")

    monkeypatch.setattr(build.urllib.request, "urlopen", failing_urlopen)
    monkeypatch.setattr(build.shutil, "which", lambda name: "/usr/bin/curl")
    monkeypatch.setattr(build.subprocess, "run", fake_run)
    pin = build.FfmpegPin("https://example.invalid/a.zip", "a.zip", "0" * 64)

    with pytest.raises(SystemExit, match="Could not download"):
        build.fetch_ffmpeg(tmp_path, pin)

    assert list(tmp_path.iterdir()) == []


def test_fetch_ffmpeg_does_not_use_curl_for_other_network_errors_or_without_curl(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    errors = [urllib.error.URLError("connection refused"), certificate_error()]
    calls: list[list[str]] = []

    def failing_urlopen(url: str, timeout: int) -> io.BytesIO:
        raise errors.pop(0) if errors else urllib.error.URLError("connection refused")

    monkeypatch.setattr(build.urllib.request, "urlopen", failing_urlopen)
    monkeypatch.setattr(build.shutil, "which", lambda name: None)
    monkeypatch.setattr(build.subprocess, "run", lambda command, check: calls.append(command))
    pin = build.FfmpegPin("https://example.invalid/a.zip", "a.zip", "0" * 64)

    with pytest.raises(SystemExit, match="Could not download"):
        build.fetch_ffmpeg(tmp_path, pin)

    assert calls == []
    assert list(tmp_path.iterdir()) == []


def test_bundle_check_requires_every_file_and_no_duplicated_library() -> None:
    expected = ["ffmpeg/bin/ffmpeg", "ffmpeg/lib/libavcodec.so.7"]
    libraries = {"libavcodec.so.7"}

    build.check_bundled_names(["ffmpeg\\bin\\ffmpeg", expected[1]], expected, libraries)
    with pytest.raises(SystemExit, match="missing"):
        build.check_bundled_names(["ffmpeg/bin/ffmpeg"], expected, libraries)
    with pytest.raises(SystemExit, match="twice"):
        build.check_bundled_names([*expected, "libavcodec.so.7"], expected, libraries)


def test_exclude_binaries_filters_the_spec_before_the_archive_is_built() -> None:
    spec = "a = Analysis()\npyz = PYZ(a.pure)\n"

    result = build.exclude_binaries(spec, {"libmvec.so.1"})

    assert result.index("a.binaries = [") < result.index("pyz = PYZ(")
    assert "'libmvec.so.1'" in result
    with pytest.raises(SystemExit, match="spec layout"):
        build.exclude_binaries("a = Analysis()\n", {"libmvec.so.1"})


def write_analysis(work_dir: Path, binaries: list[tuple[str, str, str]]) -> None:
    table = work_dir / "dubilant" / "Analysis-00.toc"
    table.parent.mkdir(parents=True, exist_ok=True)
    table.write_text(repr((binaries,)), encoding="utf-8")


def test_glibc_check_covers_the_bundled_programs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ffmpeg = tmp_path / "ffmpeg" / "bin" / "ffmpeg"
    ffmpeg.parent.mkdir(parents=True)
    ffmpeg.write_bytes(b"\x7fELF")
    host_library = tmp_path / "libmvec.so.1"
    host_library.write_bytes(b"\x7fELF")
    versions = {ffmpeg: "2.36", host_library: "2.99"}
    monkeypatch.setattr(build, "highest_glibc", lambda binary: versions.get(binary))

    (tmp_path / "dubilant-exe").write_bytes(b"\x7fELF")

    write_analysis(tmp_path, [])
    with pytest.raises(SystemExit, match="not part of the analysis"):
        build.check_glibc(tmp_path / "dubilant-exe", tmp_path, "2.35")

    write_analysis(tmp_path, [("ffmpeg/bin/ffmpeg", str(ffmpeg), "BINARY")])
    with pytest.raises(SystemExit, match="Deno is not part of the analysis"):
        build.check_glibc(tmp_path / "dubilant-exe", tmp_path, "2.35")

    deno = tmp_path / "deno"
    deno.write_bytes(b"\x7fELF")
    bundled_deno = ("deno/deno", str(deno), "BINARY")
    versions[deno] = "2.38"
    write_analysis(tmp_path, [("ffmpeg/bin/ffmpeg", str(ffmpeg), "BINARY"), bundled_deno])
    with pytest.raises(SystemExit, match="deno needs GLIBC_2.38"):
        build.check_glibc(tmp_path / "dubilant-exe", tmp_path, "2.35")

    write_analysis(
        tmp_path,
        [
            ("ffmpeg/bin/ffmpeg", str(ffmpeg), "BINARY"),
            ("libmvec.so.1", str(host_library), "BINARY"),
            bundled_deno,
        ],
    )
    del versions[deno]
    with pytest.raises(SystemExit, match="ffmpeg needs GLIBC_2.36") as failure:
        build.check_glibc(tmp_path / "dubilant-exe", tmp_path, "2.35")
    assert "libmvec" not in str(failure.value)

    extension = tmp_path / "_rust.abi3.so"
    extension.write_bytes(b"\x7fELF")
    versions = {extension: "2.37"}
    bundled = ("ffmpeg/bin/ffmpeg", str(ffmpeg), "BINARY")
    write_analysis(
        tmp_path, [bundled, bundled_deno, ("_rust.abi3.so", str(extension), "EXTENSION")]
    )
    with pytest.raises(SystemExit, match="_rust.abi3.so needs GLIBC_2.37"):
        build.check_glibc(tmp_path / "dubilant-exe", tmp_path, "2.35")

    extension.unlink()
    with pytest.raises(SystemExit, match="does not exist"):
        build.check_glibc(tmp_path / "dubilant-exe", tmp_path, "2.35")


def test_bundle_check_rejects_a_host_library() -> None:
    with pytest.raises(SystemExit, match="Host libraries"):
        build.check_bundled_names(["ffmpeg/bin/ffmpeg", "libmvec.so.1"], [], set())


def test_build_verifies_the_archive_before_extracting_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pin = build.FfmpegPin("https://example.invalid/a.zip", "a.zip", "0" * 64)
    monkeypatch.setattr(build, "platform_label", lambda: "linux-x86_64")
    monkeypatch.setattr(build, "ffmpeg_pin", lambda label: pin)

    def fail_extract(*args: object) -> list[Path]:
        raise AssertionError("extracted an unverified archive")

    monkeypatch.setattr(build, "extract_ffmpeg", fail_extract)
    (tmp_path / "a.zip").write_bytes(b"tampered")

    with pytest.raises(SystemExit, match="SHA256 mismatch"):
        build.build(tmp_path / "dist", tmp_path / "work", "ignore", tmp_path)


def test_build_adds_filters_and_checks_the_bundled_programs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    program = tmp_path / "work" / "ffmpeg" / "bin" / "ffmpeg"
    library = tmp_path / "work" / "ffmpeg" / "lib" / "libavcodec.so.7"
    pin = build.FfmpegPin("https://example.invalid/a.zip", "a.zip", "0" * 64)
    monkeypatch.setattr(build, "platform_label", lambda: "linux-x86_64")
    monkeypatch.setattr(build, "ffmpeg_pin", lambda label: pin)
    monkeypatch.setattr(build, "verify_ffmpeg_archive", lambda archive, sha256: None)
    monkeypatch.setattr(build, "extract_ffmpeg", lambda *args: [program, library])
    deno = tmp_path / "venv" / "bin" / "deno"
    monkeypatch.setattr(build, "find_deno", lambda: deno)
    commands: list[list[str]] = []
    checked: list[tuple[list[str], set[str]]] = []
    name = "dubilant.exe" if sys.platform == "win32" else "dubilant"

    def fake_run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        commands.append(command)
        if "PyInstaller.utils.cliutils.makespec" in command:
            (tmp_path / "work").mkdir(exist_ok=True)
            (tmp_path / "work" / "dubilant.spec").write_text("pyz = PYZ(a.pure)\n")
        else:
            (tmp_path / "dist").mkdir()
            (tmp_path / "dist" / name).write_bytes(b"binary")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(build.subprocess, "run", fake_run)
    monkeypatch.setattr(
        build,
        "check_bundle",
        lambda executable, expected, libraries: checked.append((expected, libraries)),
    )

    build.build(tmp_path / "dist", tmp_path / "work", "ignore", tmp_path)

    assert f"{program}{os.pathsep}ffmpeg/bin" in commands[0]
    assert f"{library}{os.pathsep}ffmpeg/lib" in commands[0]
    assert f"{deno}{os.pathsep}deno" in commands[0]
    spec = (tmp_path / "work" / "dubilant.spec").read_text()
    assert "'libavcodec.so.7'" in spec and "'libmvec.so.1'" in spec
    programs = ["ffmpeg/bin/ffmpeg", "ffmpeg/lib/libavcodec.so.7", "deno/deno"]
    assert checked == [(programs, {"libavcodec.so.7"})]


@pytest.mark.parametrize(("arguments", "runs_selftest"), [([], True), (["--help"], False)])
def test_entry_point_runs_the_self_test_only_without_arguments(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    arguments: list[str],
    runs_selftest: bool,
) -> None:
    calls: list[str] = []
    for name in ("ffmpeg_selftest", "javascript_selftest"):
        selftest = ModuleType(name)
        selftest.__dict__["run"] = lambda directory, name=name: calls.append(name) or 0
        monkeypatch.setitem(sys.modules, name, selftest)
    monkeypatch.setattr(cli, "app", lambda **kwargs: calls.append("cli"))
    monkeypatch.setattr(sys, "argv", ["dubilant", *arguments])
    monkeypatch.setenv(build.SELFTEST_VARIABLE, str(tmp_path))

    try:
        runpy.run_path(str(ROOT / "packaging" / "pyinstaller_entry.py"))
    except SystemExit as error:
        assert error.code == 0

    selftests = ["ffmpeg_selftest", "javascript_selftest"]
    assert calls == (selftests if runs_selftest else ["cli"])


def test_ci_fetches_ffmpeg_before_building() -> None:
    workflow = (ROOT / ".github" / "workflows" / "build-binaries.yml").read_text(encoding="utf-8")

    assert workflow.index("build.py fetch-ffmpeg") < workflow.index("build.py build ")


def test_smoke_runs_the_self_test_with_nothing_on_path(monkeypatch: pytest.MonkeyPatch) -> None:
    selftest_environments: list[dict[str, str]] = []

    def fake_run_executable(
        executable: Path,
        *args: str,
        extra_environment: dict[str, str] | None = None,
        without: tuple[str, ...] = (),
    ) -> subprocess.CompletedProcess[str]:
        if extra_environment is not None and build.SELFTEST_VARIABLE in extra_environment:
            assert list(Path(extra_environment["PATH"]).iterdir()) == []
            selftest_environments.append(extra_environment)
            return subprocess.CompletedProcess([], 1, "", "no FFmpeg")
        stdout = f"dubilant {build.project_version()}" if args == ("--version",) else ""
        return subprocess.CompletedProcess([], 1 if "inspect" in args else 0, stdout, "")

    monkeypatch.setattr(build, "run_executable", fake_run_executable)

    with pytest.raises(SystemExit, match="bundled FFmpeg"):
        build.smoke(Path("dubilant"))

    assert len(selftest_environments) == 1
    assert build.SELFTEST_VARIABLE in selftest_environments[0]


def test_package_ships_the_license_notices(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    if sys.platform == "darwin":
        # The Mac package is a .zip made by ditto and has its own tests (test_packaging_macos.py);
        # this one checks the .tar.gz that Linux makes.
        monkeypatch.setattr(build, "platform_label", lambda: "linux-x86_64")
    executable = tmp_path / "dubilant"
    executable.write_bytes(b"binary")
    (tmp_path / build.LAUNCHER_NAME).write_bytes(b"launcher")

    archive = build.package(executable, tmp_path / "release")

    if sys.platform == "win32":
        with zipfile.ZipFile(archive) as zip_file:
            names = zip_file.namelist()
    else:
        with tarfile.open(archive) as tar_file:
            names = tar_file.getnames()
    stem = names[0].split("/")[0]
    for name in ("THIRD_PARTY_NOTICES.md", "licenses/LGPL-3.0.txt", "licenses/GPL-3.0.txt"):
        assert f"{stem}/{name}" in names
    for name in ("Deno", "V8", "ICU", "yt-dlp-ejs"):
        assert f"{stem}/licenses/{name}-LICENSE.txt" in names
    assert f"{stem}/licenses/Apache-2.0.txt" in names


def test_bundle_check_requires_the_solver_scripts() -> None:
    build.check_solver_scripts([name.replace("/", "\\") for name in build.SOLVER_SCRIPTS])
    with pytest.raises(SystemExit, match="lib.min.js"):
        build.check_solver_scripts(build.SOLVER_SCRIPTS[:1])


def test_find_deno_refuses_a_deno_that_is_not_the_locked_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    package = ModuleType("deno")
    package.__dict__["find_deno_bin"] = lambda: str(tmp_path / "deno")
    monkeypatch.setitem(sys.modules, "deno", package)
    monkeypatch.setattr(build.importlib.metadata, "version", lambda name: "2.9.8")

    def reports(version: str) -> None:
        output = f"deno {version} (stable, release)\n"
        monkeypatch.setattr(
            build.subprocess,
            "run",
            lambda command, **kwargs: subprocess.CompletedProcess(command, 0, output, ""),
        )

    reports("2.9.8")
    assert build.find_deno() == tmp_path / "deno"
    reports("2.9.80")
    with pytest.raises(SystemExit, match="not the locked deno 2.9.8"):
        build.find_deno()


def test_notices_name_the_locked_deno_and_solver_versions() -> None:
    notices = (ROOT / "packaging" / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")
    with (ROOT / "uv.lock").open("rb") as file:
        locked = {package["name"]: package["version"] for package in tomllib.load(file)["package"]}

    assert f"Deno {locked['deno']}" in notices
    assert f"yt-dlp-ejs {locked['yt-dlp-ejs']}" in notices


def test_ffmpeg_pins_are_exact_lgpl_builds_documented_in_the_notices() -> None:
    with build.FFMPEG_PINS.open("rb") as file:
        pins = tomllib.load(file)
    notices = (ROOT / "packaging" / "THIRD_PARTY_NOTICES.md").read_text(encoding="utf-8")

    assert pins["release_url"].endswith(f"/{pins['tag']}")
    assert "latest" not in pins["release_url"]
    for key in ("tag", "version", "ffmpeg_commit", "builder_commit"):
        assert pins[key] in notices
    for label in ("linux-x86_64", "windows-x86_64"):
        pin = build.ffmpeg_pin(label)
        assert "-lgpl-shared-" in pin.asset
        assert pins["version"] in pin.asset
        assert len(pin.sha256) == 64
        assert pin.asset in notices
        assert pin.sha256 in notices


def test_check_bundle_requires_the_solver_scripts(monkeypatch: pytest.MonkeyPatch) -> None:
    contents = {"deno/deno": ("", "", "", "", "b")}

    class Reader:
        def __init__(self, path: str) -> None:
            self.toc = contents

    readers = ModuleType("PyInstaller.archive.readers")
    readers.__dict__["CArchiveReader"] = Reader
    monkeypatch.setitem(sys.modules, "PyInstaller.archive.readers", readers)

    with pytest.raises(SystemExit, match="Solver scripts missing"):
        build.check_bundle(Path("dubilant"), ["deno/deno"], set())


@pytest.mark.parametrize("missing", ["FFmpeg", "JavaScript"])
def test_smoke_fails_without_the_proof_of_each_self_test(
    monkeypatch: pytest.MonkeyPatch, missing: str
) -> None:
    proofs = [f"{name} self-test passed" for name in ("FFmpeg", "JavaScript") if name != missing]

    def fake_run_executable(
        executable: Path,
        *args: str,
        extra_environment: dict[str, str] | None = None,
        without: tuple[str, ...] = (),
    ) -> subprocess.CompletedProcess[str]:
        if extra_environment is not None:
            return subprocess.CompletedProcess(args, 0, "\n".join(proofs), "")
        if args == ("--version",):
            return subprocess.CompletedProcess(args, 0, "dubilant 1.0.0\n", "")
        if args == ("--help",):
            text = "Usage: dubilant " + " ".join(build.EXPECTED_COMMANDS)
            return subprocess.CompletedProcess(args, 0, text, "")
        return subprocess.CompletedProcess(args, 1 if "inspect" in args else 0, "", "")

    monkeypatch.setattr(build, "run_executable", fake_run_executable)
    monkeypatch.setattr(build, "project_version", lambda: "1.0.0")
    name = "bundled FFmpeg" if missing == "FFmpeg" else "bundled Deno"

    with pytest.raises(SystemExit, match=f"Smoke test failed: {name}"):
        build.smoke(Path("dubilant"))


def load_packaging_module(name: str) -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        f"dubilant_packaging_{name}", ROOT / "packaging" / f"{name}.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    ("arguments", "variables", "expected"),
    [
        ([], {}, ["cli:['gui']"]),
        ([], {"_DUBILANT_GUI_SELFTEST": "1"}, ["gui_selftest"]),
        # The Windows launcher passes 'gui'; its smoke check must not open a real window.
        (["gui"], {"_DUBILANT_GUI_SELFTEST": "1"}, ["gui_selftest"]),
        (["gui"], {}, ["cli:None"]),
        (["browsers"], {"_DUBILANT_GUI_SELFTEST": "1"}, ["cli:None"]),
    ],
)
def test_entry_point_opens_the_window_or_tests_it(
    monkeypatch: pytest.MonkeyPatch,
    arguments: list[str],
    variables: dict[str, str],
    expected: list[str],
) -> None:
    calls: list[str] = []
    selftest = ModuleType("gui_selftest")
    selftest.__dict__["run"] = lambda: calls.append("gui_selftest") or 0
    monkeypatch.setitem(sys.modules, "gui_selftest", selftest)
    monkeypatch.setattr(cli, "app", lambda **kwargs: calls.append(f"cli:{kwargs.get('args')}"))
    monkeypatch.setattr(sys, "argv", ["dubilant", *arguments])
    monkeypatch.delenv(build.SELFTEST_VARIABLE, raising=False)
    monkeypatch.delenv(build.GUI_SELFTEST_VARIABLE, raising=False)
    for name, value in variables.items():
        monkeypatch.setenv(name, value)

    try:
        runpy.run_path(str(ROOT / "packaging" / "pyinstaller_entry.py"))
    except SystemExit as error:
        assert error.code == 0

    assert calls == expected


def test_launcher_and_smoke_use_the_same_names_as_the_program() -> None:
    launcher = load_packaging_module("gui_launcher")

    assert launcher.SELFTEST_VARIABLE == build.GUI_SELFTEST_VARIABLE
    assert build.NO_DISPLAY_LINE == gui_app.NO_DISPLAY


@pytest.mark.parametrize(("selftest", "exit_code"), [(False, 0), (True, 7)])
def test_launcher_starts_only_the_sibling_program(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, selftest: bool, exit_code: int
) -> None:
    launcher = load_packaging_module("gui_launcher")
    program = tmp_path / "dubilant.exe"
    program.write_bytes(b"binary")
    monkeypatch.setattr(launcher.sys, "executable", str(tmp_path / "dubilant-gui.exe"))
    started: list[tuple[list[str], dict[str, Any]]] = []

    class FakeProcess:
        def __init__(self, command: list[str], **kwargs: Any) -> None:
            started.append((command, kwargs))

        def wait(self, timeout: float) -> int:
            return 7

    monkeypatch.setattr(launcher.subprocess, "Popen", FakeProcess)
    if selftest:
        monkeypatch.setenv(launcher.SELFTEST_VARIABLE, "1")
    else:
        monkeypatch.delenv(launcher.SELFTEST_VARIABLE, raising=False)

    assert launcher.main() == exit_code

    command, options = started[0]
    assert command == [str(program), "gui"]
    assert "shell" not in options
    assert options["env"]["PYINSTALLER_RESET_ENVIRONMENT"] == "1"


def test_launcher_without_the_program_says_so(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    launcher = load_packaging_module("gui_launcher")
    monkeypatch.setattr(launcher.sys, "executable", str(tmp_path / "dubilant-gui.exe"))
    messages: list[str] = []
    monkeypatch.setattr(launcher, "show_message", messages.append)

    assert launcher.main() == 1
    assert messages == [launcher.MISSING_PROGRAM]


TK_BINARIES = [
    "python3.13/lib-dynload/_tkinter.cpython-313-x86_64-linux-gnu.so",
    "libtcl9.0.so",
    "libtcl9tk9.0.so",
]
TK_DATA = ["_tcl_data/init.tcl", "_tk_data/tk.tcl"]


@pytest.mark.parametrize(
    "binaries", [TK_BINARIES, ["_tkinter.pyd", "tcl86t.dll", "tk86t.dll"]], ids=["linux", "windows"]
)
def test_tk_bundle_check_accepts_both_platforms(binaries: list[str]) -> None:
    build.check_tk_bundle(binaries, [name.replace("/", "\\") for name in TK_DATA])


@pytest.mark.parametrize(
    ("index", "label"), [(0, "_tkinter"), (1, "Tcl library"), (2, "Tk library")]
)
def test_tk_bundle_check_requires_each_library(index: int, label: str) -> None:
    binaries = [name for position, name in enumerate(TK_BINARIES) if position != index]

    with pytest.raises(SystemExit, match=f"missing from the executable: {label}$"):
        build.check_tk_bundle(binaries, TK_DATA)


def test_tk_bundle_check_requires_the_script_folders() -> None:
    with pytest.raises(SystemExit, match="_tk_data/tk.tcl"):
        build.check_tk_bundle(TK_BINARIES, TK_DATA[:1])


def write_program(path: Path, subsystem: int) -> None:
    header = 0x80
    content = bytearray(header + 4 + 20 + 70)
    content[:2] = b"MZ"
    content[0x3C:0x40] = header.to_bytes(4, "little")
    content[header : header + 4] = b"PE\x00\x00"
    content[header + 92 : header + 94] = subsystem.to_bytes(2, "little")
    path.write_bytes(bytes(content))


def test_windows_subsystem_is_read_from_the_program_header(tmp_path: Path) -> None:
    program = tmp_path / "program.exe"
    write_program(program, 2)

    assert build.windows_subsystem(program) == build.PE_GUI_SUBSYSTEM
    program.write_bytes(b"\x7fELF")
    assert build.windows_subsystem(program) is None
    assert build.windows_subsystem(tmp_path / "missing.exe") is None


@pytest.mark.parametrize(
    ("system", "window_ok", "headless_stderr", "failed"),
    [
        ("linux", True, None, None),
        ("linux", False, None, "bundled Tk builds the window"),
        ("linux", True, "Traceback", "gui without a display"),
        ("win32", True, None, None),
        ("win32", False, None, "bundled Tk builds the window"),
    ],
)
def test_smoke_checks_the_window(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    system: str,
    window_ok: bool,
    headless_stderr: str | None,
    failed: str | None,
) -> None:
    executable = tmp_path / "dubilant"
    write_program(tmp_path / build.LAUNCHER_NAME, 2)
    ran: list[tuple[str, tuple[str, ...], tuple[str, ...]]] = []

    def fake_run_executable(
        target: Path,
        *args: str,
        extra_environment: dict[str, str] | None = None,
        without: tuple[str, ...] = (),
    ) -> subprocess.CompletedProcess[str]:
        ran.append((target.name, args, without))
        variables = extra_environment or {}
        code, stdout, stderr = 0, "", ""
        if build.SELFTEST_VARIABLE in variables:
            stdout = "FFmpeg self-test passed\nJavaScript self-test passed"
        elif build.GUI_SELFTEST_VARIABLE in variables:
            code, stdout = (0, "GUI self-test passed") if window_ok else (1, "")
        elif args == ("--version",):
            stdout = f"dubilant {build.project_version()}"
        elif args == ("--help",):
            stdout = "Usage: dubilant " + " ".join(build.EXPECTED_COMMANDS)
        elif args == ("gui",):
            code, stderr = 1, headless_stderr or f"{build.NO_DISPLAY_LINE}\n"
        elif "inspect" in args:
            code = 1
        return subprocess.CompletedProcess([], code, stdout, stderr)

    monkeypatch.setattr(build, "run_executable", fake_run_executable)
    monkeypatch.setattr(build.sys, "platform", system)

    if failed is None:
        build.smoke(executable)
    else:
        with pytest.raises(SystemExit, match=failed):
            build.smoke(executable)

    if system == "linux":
        assert ("dubilant", ("gui",), build.DISPLAY_VARIABLES) in ran
    else:
        assert (build.LAUNCHER_NAME, (), ()) in ran


def test_windows_build_hides_the_console_and_builds_the_launcher(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pin = build.FfmpegPin("https://example.invalid/a.zip", "a.zip", "0" * 64)
    monkeypatch.setattr(build, "platform_label", lambda: "windows-x86_64")
    monkeypatch.setattr(build, "ffmpeg_pin", lambda label: pin)
    monkeypatch.setattr(build, "verify_ffmpeg_archive", lambda archive, sha256: None)
    monkeypatch.setattr(build, "extract_ffmpeg", lambda *args: [])
    monkeypatch.setattr(build, "find_deno", lambda: tmp_path / "deno.exe")
    monkeypatch.setattr(build, "check_bundle", lambda *args: None)
    commands: list[list[str]] = []
    (tmp_path / "work").mkdir()
    (tmp_path / "dist").mkdir()
    for name in ("dubilant", "dubilant.exe", build.LAUNCHER_NAME):
        (tmp_path / "dist" / name).write_bytes(b"binary")

    def fake_run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        commands.append(command)
        (tmp_path / "work" / "dubilant.spec").write_text("pyz = PYZ(a.pure)\n")
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(build.subprocess, "run", fake_run)

    build.build(tmp_path / "dist", tmp_path / "work", "ignore", tmp_path)

    makespec, _, launcher = commands
    assert makespec[makespec.index("--hide-console") + 1] == "hide-early"
    assert "--windowed" in launcher and str(build.LAUNCHER_SCRIPT) in launcher


def test_windows_archive_ships_the_launcher(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    executable = tmp_path / "dubilant.exe"
    executable.write_bytes(b"binary")
    (tmp_path / build.LAUNCHER_NAME).write_bytes(b"launcher")
    monkeypatch.setattr(build, "platform_label", lambda: "windows-x86_64")
    monkeypatch.setattr(build.sys, "platform", "win32")

    archive = build.package(executable, tmp_path / "release")

    with zipfile.ZipFile(archive) as zip_file:
        names = [name.split("/", 1)[1] for name in zip_file.namelist()]
    assert "dubilant.exe" in names and build.LAUNCHER_NAME in names


def test_ci_runs_the_window_tests_on_a_display_instead_of_skipping_them() -> None:
    checks = (ROOT / ".github" / "workflows" / "checks.yml").read_text(encoding="utf-8")
    binaries = (ROOT / ".github" / "workflows" / "build-binaries.yml").read_text(encoding="utf-8")

    # Linux (virtual display), Windows, and macOS (the system display; no Xvfb there).
    assert checks.count('DUBILANT_REQUIRE_GUI_TESTS: "1"') == 3
    assert "xvfb-run -a uv run pytest" in checks
    macos_step = checks.split("Run tests (macOS)", 1)[1].split("- name:", 1)[0]
    assert "xvfb" not in macos_step and "runner.os == 'macOS'" in macos_step
    assert "xvfb-run -a" in binaries
    assert binaries.index("xvfb-run -a") < binaries.index("build.py smoke")
