"""Tests for the pure helpers of ``packaging/build.py`` (no binary is built)."""

import hashlib
import importlib.util
import io
import os
import runpy
import subprocess
import sys
import tarfile
import tomllib
import zipfile
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from dubilant.presentation import cli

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


def test_glibc_check_covers_the_bundled_ffmpeg(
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

    write_analysis(
        tmp_path,
        [
            ("ffmpeg/bin/ffmpeg", str(ffmpeg), "BINARY"),
            ("libmvec.so.1", str(host_library), "BINARY"),
        ],
    )
    with pytest.raises(SystemExit, match="ffmpeg needs GLIBC_2.36") as failure:
        build.check_glibc(tmp_path / "dubilant-exe", tmp_path, "2.35")
    assert "libmvec" not in str(failure.value)

    extension = tmp_path / "_rust.abi3.so"
    extension.write_bytes(b"\x7fELF")
    versions = {extension: "2.37"}
    bundled = ("ffmpeg/bin/ffmpeg", str(ffmpeg), "BINARY")
    write_analysis(tmp_path, [bundled, ("_rust.abi3.so", str(extension), "EXTENSION")])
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


def test_build_adds_filters_and_checks_the_bundled_ffmpeg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    program = tmp_path / "work" / "ffmpeg" / "bin" / "ffmpeg"
    library = tmp_path / "work" / "ffmpeg" / "lib" / "libavcodec.so.7"
    pin = build.FfmpegPin("https://example.invalid/a.zip", "a.zip", "0" * 64)
    monkeypatch.setattr(build, "platform_label", lambda: "linux-x86_64")
    monkeypatch.setattr(build, "ffmpeg_pin", lambda label: pin)
    monkeypatch.setattr(build, "verify_ffmpeg_archive", lambda archive, sha256: None)
    monkeypatch.setattr(build, "extract_ffmpeg", lambda *args: [program, library])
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
        "check_bundled_ffmpeg",
        lambda executable, expected, libraries: checked.append((expected, libraries)),
    )

    build.build(tmp_path / "dist", tmp_path / "work", "ignore", tmp_path)

    assert f"{program}{os.pathsep}ffmpeg/bin" in commands[0]
    assert f"{library}{os.pathsep}ffmpeg/lib" in commands[0]
    spec = (tmp_path / "work" / "dubilant.spec").read_text()
    assert "'libavcodec.so.7'" in spec and "'libmvec.so.1'" in spec
    assert checked == [(["ffmpeg/bin/ffmpeg", "ffmpeg/lib/libavcodec.so.7"], {"libavcodec.so.7"})]


@pytest.mark.parametrize(("arguments", "runs_selftest"), [([], True), (["--help"], False)])
def test_entry_point_runs_the_self_test_only_without_arguments(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    arguments: list[str],
    runs_selftest: bool,
) -> None:
    calls: list[str] = []
    selftest = ModuleType("ffmpeg_selftest")
    selftest.__dict__["run"] = lambda directory: calls.append("selftest") or 0
    monkeypatch.setitem(sys.modules, "ffmpeg_selftest", selftest)
    monkeypatch.setattr(cli, "app", lambda **kwargs: calls.append("cli"))
    monkeypatch.setattr(sys, "argv", ["dubilant", *arguments])
    monkeypatch.setenv(build.SELFTEST_VARIABLE, str(tmp_path))

    try:
        runpy.run_path(str(ROOT / "packaging" / "pyinstaller_entry.py"))
    except SystemExit as error:
        assert error.code == 0

    assert calls == (["selftest"] if runs_selftest else ["cli"])


def test_ci_fetches_ffmpeg_before_building() -> None:
    workflow = (ROOT / ".github" / "workflows" / "build-binaries.yml").read_text(encoding="utf-8")

    assert workflow.index("build.py fetch-ffmpeg") < workflow.index("build.py build ")


def test_smoke_runs_the_self_test_with_nothing_on_path(monkeypatch: pytest.MonkeyPatch) -> None:
    selftest_environments: list[dict[str, str]] = []

    def fake_run_executable(
        executable: Path, *args: str, extra_environment: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        if extra_environment is not None:
            assert list(Path(extra_environment["PATH"]).iterdir()) == []
            selftest_environments.append(extra_environment)
            return subprocess.CompletedProcess([], 1, "", "no FFmpeg")
        stdout = f"dubilant {build.project_version()}" if args == ("--version",) else ""
        return subprocess.CompletedProcess([], 1 if args[0] == "inspect" else 0, stdout, "")

    monkeypatch.setattr(build, "run_executable", fake_run_executable)

    with pytest.raises(SystemExit, match="bundled FFmpeg"):
        build.smoke(Path("dubilant"))

    assert len(selftest_environments) == 1
    assert build.SELFTEST_VARIABLE in selftest_environments[0]


def test_package_ships_the_license_notices(tmp_path: Path) -> None:
    executable = tmp_path / "dubilant"
    executable.write_bytes(b"binary")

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
