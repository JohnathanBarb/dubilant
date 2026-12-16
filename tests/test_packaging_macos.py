"""Tests for the macOS part of ``packaging/build.py`` (ADR 008). Nothing runs on a Mac here."""

import hashlib
import importlib.util
import io
import os
import struct
import subprocess
import tarfile
import tomllib
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]
NOTICES = ROOT / "packaging" / "THIRD_PARTY_NOTICES.md"


def load_build_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "dubilant_packaging_build_macos", ROOT / "packaging" / "build.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build = load_build_module()

ARM64 = 0x0100000C
X86_64 = 0x01000007
LC_BUILD_VERSION = 0x32
LC_VERSION_MIN_MACOSX = 0x24
LC_LOAD_DYLIB = 0x0C
LC_LOAD_WEAK_DYLIB = 0x80000018


def encode_version(major: int, minor: int, patch: int = 0) -> int:
    return (major << 16) | (minor << 8) | patch


def load_command(command: int, payload: bytes) -> bytes:
    length = (8 + len(payload) + 7) // 8 * 8
    return struct.pack("<II", command, length) + payload.ljust(length - 8, b"\0")


def build_version(minimum: int, platform: int = 1) -> bytes:
    return load_command(LC_BUILD_VERSION, struct.pack("<5I", platform, minimum, 0, 0, 0)[:20])


def dylib(name: str, command: int = LC_LOAD_DYLIB) -> bytes:
    return load_command(command, struct.pack("<4I", 24, 0, 0, 0) + name.encode() + b"\0")


def macho_bytes(cpu: int = ARM64, commands: tuple[bytes, ...] = ()) -> bytes:
    body = b"".join(commands)
    header = struct.pack("<8I", 0xFEEDFACF, cpu, 0, 2, len(commands), len(body), 0, 0)
    return header + body


def write_macho(path: Path, **kwargs: Any) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(macho_bytes(**kwargs))
    return path


def test_platform_label_names_apple_silicon_only(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(build.sys, "platform", "darwin")
    for machine in ("arm64", "aarch64"):
        monkeypatch.setattr(build.platform, "machine", lambda machine=machine: machine)
        assert build.platform_label() == "macos-arm64"

    monkeypatch.setattr(build.platform, "machine", lambda: "x86_64")
    with pytest.raises(SystemExit):
        build.platform_label()


def test_the_pinned_sources_match_the_notices() -> None:
    notices = NOTICES.read_text(encoding="utf-8")
    sources = build.macos_sources()

    assert [source.name for source in sources] == ["lame", "opus", "ffmpeg"]
    for source in sources:
        assert source.pin.url.startswith("https://")
        assert len(source.pin.sha256) == 64
        assert source.pin.asset in notices
        assert source.pin.sha256 in notices
        assert source.directory == source.pin.asset.removesuffix(".tar.xz").removesuffix(".tar.gz")


def test_the_macos_sources_are_the_versions_of_the_adr() -> None:
    adr = (ROOT / "specs" / "decisions" / "008-macos-binary.md").read_text(encoding="utf-8")

    for source in build.macos_sources():
        assert source.pin.sha256 in adr


def test_ffmpeg_is_configured_for_lgpl_only() -> None:
    options = build.macos_configure_options("ffmpeg", Path("/prefix"))

    for forbidden in ("--enable-gpl", "--enable-nonfree", "--enable-version3"):
        assert forbidden not in options
    for required in (
        "--disable-gpl",
        "--disable-nonfree",
        "--disable-version3",
        "--disable-autodetect",
        "--enable-static",
        "--disable-shared",
        "--enable-libmp3lame",
        "--enable-libopus",
        "--enable-securetransport",
    ):
        assert required in options
    assert any("-mmacosx-version-min=12.0" in option for option in options)
    assert all(option.startswith("--") for option in options)


@pytest.mark.parametrize("name", ["lame", "opus"])
def test_the_libraries_are_built_static_without_programs(name: str) -> None:
    prefix = Path("/prefix")
    options = build.macos_configure_options(name, prefix)

    assert f"--prefix={prefix}" in options
    assert "--disable-shared" in options and "--enable-static" in options


def test_lame_is_built_without_its_decoder() -> None:
    # LAME 4.1 stops at 'configure: error: libmpg123 not found' without this option; only the
    # encoder is needed, and the runner has no mpg123 to find.
    assert "--disable-decoder" in build.macos_configure_options("lame", Path("/prefix"))
    assert "--disable-frontend" in build.macos_configure_options("lame", Path("/prefix"))


def write_archive(path: Path, directory: str, files: dict[str, bytes]) -> bytes:
    with tarfile.open(path, "w:gz") as tar_file:
        for name, content in files.items():
            info = tarfile.TarInfo(f"{directory}/{name}")
            info.size = len(content)
            tar_file.addfile(info, io.BytesIO(content))
    return path.read_bytes()


def test_extract_source_needs_the_configure_script(tmp_path: Path) -> None:
    archive = tmp_path / "a.tar.gz"
    write_archive(archive, "a-1", {"configure": b"#!/bin/sh\n"})
    assert build.extract_source(archive, tmp_path / "out", "a-1").name == "a-1"

    write_archive(archive, "a-1", {"README": b"x"})
    with pytest.raises(SystemExit, match="does not contain a-1/configure"):
        build.extract_source(archive, tmp_path / "other", "a-1")


@pytest.mark.parametrize("mode", ["w:gz", "w:xz"])
def test_extract_source_explains_a_truncated_archive(mode: str, tmp_path: Path) -> None:
    archive = tmp_path / "a.tar"
    with tarfile.open(archive, mode) as tar_file:
        info = tarfile.TarInfo("a-1/configure")
        content = os.urandom(200_000)
        info.size = len(content)
        tar_file.addfile(info, io.BytesIO(content))
    archive.write_bytes(archive.read_bytes()[:-3000])

    with pytest.raises(SystemExit, match="a.tar is truncated or corrupt"):
        build.extract_source(archive, tmp_path / "out", "a-1")


def test_extract_source_explains_a_file_that_is_not_an_archive(tmp_path: Path) -> None:
    archive = tmp_path / "a.tar.gz"
    archive.write_bytes(b"this is not an archive at all" * 50)

    with pytest.raises(SystemExit, match="a.tar.gz is truncated or corrupt"):
        build.extract_source(archive, tmp_path / "out", "a-1")


def test_extract_source_refuses_paths_outside_the_folder(tmp_path: Path) -> None:
    archive = tmp_path / "evil.tar"
    with tarfile.open(archive, "w") as tar_file:
        info = tarfile.TarInfo("../escaped")
        info.size = 1
        tar_file.addfile(info, io.BytesIO(b"x"))

    with pytest.raises(tarfile.TarError):
        build.extract_source(archive, tmp_path / "out", "a-1")
    assert not (tmp_path / "escaped").exists()


@pytest.fixture
def on_macos(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(build, "platform_label", lambda: build.MACOS_LABEL)


@pytest.mark.parametrize("label", ["linux-x86_64", "windows-x86_64"])
def test_compile_ffmpeg_refuses_to_run_outside_macos(
    label: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(build, "platform_label", lambda: label)

    def fail(*args: object, **kwargs: object) -> None:
        raise AssertionError("started to compile outside macOS")

    monkeypatch.setattr(build.subprocess, "run", fail)
    monkeypatch.setattr(build, "extract_source", fail)

    with pytest.raises(SystemExit, match="compile-ffmpeg runs only on macos-arm64"):
        build.compile_ffmpeg(tmp_path, tmp_path / "work", tmp_path / "out")
    assert not (tmp_path / "work").exists()


def test_compile_ffmpeg_checks_every_hash_before_extracting(
    on_macos: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for source in build.macos_sources()[:-1]:
        (tmp_path / source.pin.asset).write_bytes(b"not the pinned source")

    def fail(*args: object, **kwargs: object) -> None:
        raise AssertionError("extracted or ran something before verifying")

    monkeypatch.setattr(build, "extract_source", fail)
    monkeypatch.setattr(build.subprocess, "run", fail)

    with pytest.raises(SystemExit, match="SHA256 mismatch"):
        build.compile_ffmpeg(tmp_path, tmp_path / "work", tmp_path / "out")


def test_compile_ffmpeg_builds_in_order_for_macos_12(
    on_macos: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(build, "verify_ffmpeg_archive", lambda archive, sha256: None)
    monkeypatch.setattr(build.shutil, "which", lambda tool: f"/usr/bin/{tool}")
    runs: list[tuple[str, list[str], str]] = []

    def fake_extract(archive: Path, destination: Path, directory: str) -> Path:
        tree = destination / directory
        tree.mkdir(parents=True)
        return tree

    def fake_run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        runs.append((Path(kwargs["cwd"]).name, command, kwargs["env"]["MACOSX_DEPLOYMENT_TARGET"]))
        if command[0] == "make" and command[1] == "install":
            for program in ("ffmpeg", "ffprobe"):
                (tmp_path / "work" / "prefix" / "bin").mkdir(parents=True, exist_ok=True)
                (tmp_path / "work" / "prefix" / "bin" / program).write_bytes(b"x")
        return subprocess.CompletedProcess(command, 0)

    checked: list[Path] = []
    monkeypatch.setattr(build, "extract_source", fake_extract)
    monkeypatch.setattr(build.subprocess, "run", fake_run)
    monkeypatch.setattr(build, "check_macos_ffmpeg", checked.append)

    installed = build.compile_ffmpeg(tmp_path, tmp_path / "work", tmp_path / "out")

    folders = [folder for folder, command, _ in runs if command[0] == "make" and "-j" in command]
    assert folders == ["lame-4.1", "opus-1.6.1", "ffmpeg-8.1.4"]
    assert {target for _, _, target in runs} == {"12.0"}
    assert [path.name for path in installed] == ["ffmpeg", "ffprobe"]
    assert checked == [tmp_path / "out"]


LGPL_TEXT = (
    "ffmpeg is free software; you can redistribute it under the\n"
    "GNU Lesser General Public\nLicense as published"
)


def test_the_license_check_accepts_an_lgpl_build_with_broken_lines() -> None:
    version = "ffmpeg version 8.1.4\n  configuration: --disable-gpl --disable-version3\n"

    build.check_ffmpeg_license(version, LGPL_TEXT)


@pytest.mark.parametrize("option", ["--enable-gpl", "--enable-nonfree", "--enable-version3"])
def test_the_license_check_rejects_gpl_and_nonfree_builds(option: str) -> None:
    version = f"ffmpeg version 8.1.4\n  configuration: --prefix=/x {option}\n"

    with pytest.raises(SystemExit, match=option):
        build.check_ffmpeg_license(version, LGPL_TEXT)


def test_the_license_check_rejects_a_gpl_text_and_a_missing_configuration() -> None:
    with pytest.raises(SystemExit, match="Lesser"):
        build.check_ffmpeg_license(
            "configuration: --disable-gpl\n", "under the terms of the GNU General Public License"
        )
    with pytest.raises(SystemExit, match="configuration"):
        build.check_ffmpeg_license("ffmpeg version 8.1.4\n", LGPL_TEXT)


PROTOCOLS = "Supported file protocols:\nInput:\n  file\n  https\nOutput:\n  file\n"
ENCODERS = " A....D libmp3lame  libmp3lame MP3\n A....D libopus  libopus Opus\n"


def test_the_feature_check_wants_https_mp3_and_opus() -> None:
    build.check_ffmpeg_features(PROTOCOLS, ENCODERS)

    with pytest.raises(SystemExit, match="https"):
        build.check_ffmpeg_features(PROTOCOLS.replace("https", "tcp"), ENCODERS)
    with pytest.raises(SystemExit, match="https"):
        # Only an output protocol does not count.
        build.check_ffmpeg_features("Input:\n  file\nOutput:\n  https\n", ENCODERS)
    with pytest.raises(SystemExit, match="libopus"):
        build.check_ffmpeg_features(PROTOCOLS, ENCODERS.replace("libopus", "opus"))


def test_read_macho_reads_the_architecture_system_and_libraries(tmp_path: Path) -> None:
    path = write_macho(
        tmp_path / "program",
        commands=(
            build_version(encode_version(12, 0)),
            dylib("/usr/lib/libSystem.B.dylib"),
            dylib("/opt/homebrew/lib/libx.dylib", LC_LOAD_WEAK_DYLIB),
        ),
    )

    macho = build.read_macho(path)

    assert macho == build.MachO(
        "arm64", (12, 0, 0), ("/usr/lib/libSystem.B.dylib", "/opt/homebrew/lib/libx.dylib")
    )


def test_read_macho_understands_the_older_version_command(tmp_path: Path) -> None:
    command = load_command(LC_VERSION_MIN_MACOSX, struct.pack("<2I", encode_version(10, 15, 4), 0))

    macho = build.read_macho(write_macho(tmp_path / "old", cpu=X86_64, commands=(command,)))

    assert macho is not None
    assert (macho.architecture, macho.minimum_system) == ("x86_64", (10, 15, 4))


def test_read_macho_ignores_other_platforms_and_other_files(tmp_path: Path) -> None:
    ios = write_macho(tmp_path / "ios", commands=(build_version(encode_version(17, 0), 2),))
    assert build.read_macho(ios) == build.MachO("arm64", None, ())

    (tmp_path / "script.py").write_text("print('hi')\n")
    (tmp_path / "empty").write_bytes(b"")
    assert build.read_macho(tmp_path / "script.py") is None
    assert build.read_macho(tmp_path / "empty") is None


def test_read_macho_reports_a_universal_file(tmp_path: Path) -> None:
    path = tmp_path / "fat"
    path.write_bytes(b"\xca\xfe\xba\xbe" + (2).to_bytes(4, "big") + b"\0" * 40)

    assert build.read_macho(path) == build.MachO("universal", None, ())


def test_java_class_files_are_not_mistaken_for_a_universal_file(tmp_path: Path) -> None:
    path = tmp_path / "Thing.class"
    path.write_bytes(b"\xca\xfe\xba\xbe\x00\x00\x00\x41" + b"\0" * 20)

    assert build.read_macho(path) is None


def test_read_macho_fails_on_a_truncated_or_corrupt_header(tmp_path: Path) -> None:
    good = macho_bytes(commands=(build_version(encode_version(12, 0)),))
    truncated = tmp_path / "truncated"
    truncated.write_bytes(good[:-4])
    with pytest.raises(SystemExit, match="truncated"):
        build.read_macho(truncated)

    corrupt = tmp_path / "corrupt"
    corrupt.write_bytes(good[:32] + struct.pack("<II", LC_BUILD_VERSION, 4) + good[40:])
    with pytest.raises(SystemExit, match="corrupt"):
        build.read_macho(corrupt)

    short = tmp_path / "short"
    short.write_bytes(good[:20])
    with pytest.raises(SystemExit, match="Cannot read"):
        build.read_macho(short)


def test_macho_problems_name_each_reason(tmp_path: Path) -> None:
    path = Path("bin/ffmpeg")
    fine = build.MachO("arm64", (12, 0, 0), ("/usr/lib/libz.1.dylib", "/System/Library/X"))

    assert build.macho_problems(path, fine, system_libraries_only=True) == []
    wrong = build.MachO("x86_64", (13, 0, 0), ("/opt/homebrew/lib/libx.dylib", "@rpath/libx.dylib"))
    problems = build.macho_problems(path, wrong, system_libraries_only=True)
    assert len(problems) == 4
    assert any("x86_64" in problem for problem in problems)
    assert any("13.0.0" in problem for problem in problems)
    # Libraries inside the bundle may use @rpath; only our own programs are held to the system.
    assert len(build.macho_problems(path, wrong, system_libraries_only=False)) == 2
    assert build.macho_problems(
        path, build.MachO("universal", None, ()), system_libraries_only=False
    )


def test_a_program_without_a_minimum_version_is_an_error() -> None:
    path = Path("lib/libx.dylib")
    silent = build.MachO("arm64", None, ("/usr/lib/libSystem.B.dylib",))

    problems = build.macho_problems(path, silent, system_libraries_only=True)

    assert problems == [f"{path}: does not declare a minimum macOS version"]


def test_check_macho_files_fails_on_a_file_without_a_minimum_version(tmp_path: Path) -> None:
    program = write_macho(tmp_path / "ffmpeg", commands=(build_version(encode_version(12, 0)),))
    write_macho(tmp_path / "lib" / "libsilent.dylib", commands=(dylib("@rpath/libx.dylib"),))

    with pytest.raises(SystemExit, match="libsilent.dylib: does not declare a minimum"):
        build.check_macho_files(tmp_path, {program})


def test_check_macho_files_checks_everything_and_counts(tmp_path: Path) -> None:
    program = write_macho(
        tmp_path / "bin" / "ffmpeg",
        commands=(build_version(encode_version(12, 0)), dylib("/usr/lib/libSystem.B.dylib")),
    )
    write_macho(
        tmp_path / "lib" / "libpython.dylib",
        commands=(build_version(encode_version(11, 0)), dylib("@rpath/libx.dylib")),
    )
    (tmp_path / "notes.txt").write_text("text")

    assert build.check_macho_files(tmp_path, {program}) == 2

    write_macho(tmp_path / "lib" / "libintel.dylib", cpu=X86_64)
    with pytest.raises(SystemExit, match="libintel.dylib: architecture x86_64"):
        build.check_macho_files(tmp_path, {program})


def test_check_macho_files_does_not_count_a_link_twice(tmp_path: Path) -> None:
    program = write_macho(tmp_path / "ffmpeg", commands=(build_version(encode_version(12, 0)),))
    try:
        (tmp_path / "link").symlink_to(program)
    except OSError:
        pytest.skip("This system does not let the test create links.")

    assert build.check_macho_files(tmp_path, {program}) == 1


def test_check_macho_files_refuses_a_folder_without_programs(tmp_path: Path) -> None:
    (tmp_path / "notes.txt").write_text("text")

    with pytest.raises(SystemExit, match="No Mach-O file"):
        build.check_macho_files(tmp_path, set())


def test_check_macho_files_holds_our_programs_to_the_system_libraries(tmp_path: Path) -> None:
    program = write_macho(tmp_path / "ffmpeg", commands=(dylib("/opt/homebrew/lib/libx.dylib"),))

    with pytest.raises(SystemExit, match="outside /usr/lib and /System/Library"):
        build.check_macho_files(tmp_path, {program})


SPEC = """a = Analysis(['x.py'])
coll = COLLECT(a.binaries)
app = BUNDLE(
    coll,
    name='dubilant.app',
    icon=None,
    bundle_identifier='io.github.example.dubilant',
)
"""


def test_the_bundle_spec_gets_its_version_and_plist_before_signing() -> None:
    spec = build.macos_bundle_spec(SPEC, "1.2.3")

    assert spec.count("app = BUNDLE(") == 1
    namespace: dict[str, Any] = {}
    captured: dict[str, Any] = {}

    def fake_bundle(*args: object, **kwargs: Any) -> str:
        captured.update(kwargs)
        return "bundle"

    namespace.update(
        Analysis=lambda *a, **k: type("A", (), {"binaries": []})(),
        COLLECT=lambda *a, **k: "coll",
        BUNDLE=fake_bundle,
    )
    exec(compile(spec, "dubilant.spec", "exec"), namespace)  # noqa: S102
    assert captured["version"] == "1.2.3"
    assert captured["bundle_identifier"] == "io.github.example.dubilant"
    assert captured["info_plist"] == {
        "CFBundleVersion": "1.2.3",
        "LSMinimumSystemVersion": "12.0",
        "NSHighResolutionCapable": True,
    }


@pytest.mark.parametrize("spec", ["a = 1\n", SPEC + SPEC])
def test_the_bundle_spec_must_have_exactly_one_bundle(spec: str) -> None:
    with pytest.raises(SystemExit, match="no single BUNDLE"):
        build.macos_bundle_spec(spec, "1.2.3")


EXPECTED = ["ffmpeg/bin/ffmpeg", "ffmpeg/bin/ffprobe", "deno/deno"]


def make_bundle(tmp_path: Path, *, skip: str = "") -> Path:
    app = tmp_path / "dubilant.app"
    frameworks = app / "Contents" / "Frameworks"
    files = [
        *EXPECTED,
        "_tkinter.cpython-313-darwin.so",
        "libtcl9.0.dylib",
        "libtcl9tk9.0.dylib",
        *build.SOLVER_SCRIPTS,
        "_tcl_data/init.tcl",
        "_tk_data/tk.tcl",
    ]
    for name in files:
        if name != skip:
            path = frameworks / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"x")
            path.chmod(0o755)
    return app


def test_the_bundle_check_accepts_a_complete_application(tmp_path: Path) -> None:
    build.check_macos_bundle(make_bundle(tmp_path), EXPECTED)


@pytest.mark.parametrize(
    "missing", ["ffmpeg/bin/ffmpeg", "deno/deno", "libtcl9tk9.0.dylib", "_tk_data/tk.tcl"]
)
def test_the_bundle_check_fails_for_each_missing_part(tmp_path: Path, missing: str) -> None:
    app = make_bundle(tmp_path, skip=missing)

    with pytest.raises(SystemExit):
        build.check_macos_bundle(app, EXPECTED)


def test_the_bundle_check_requires_the_solver_scripts(tmp_path: Path) -> None:
    script = build.SOLVER_SCRIPTS[0]
    app = make_bundle(tmp_path, skip=script)

    with pytest.raises(SystemExit):
        build.check_macos_bundle(app, EXPECTED)


def test_the_tk_check_knows_the_macos_library_names() -> None:
    build.check_tk_bundle(
        ["_tkinter.cpython-313-darwin.so", "libtcl9.0.dylib", "libtcl9tk9.0.dylib"],
        ["_tcl_data/init.tcl", "_tk_data/tk.tcl"],
    )


def fake_ffmpeg_dir(tmp_path: Path) -> Path:
    for name in build.MACOS_FFMPEG_PROGRAMS:
        (tmp_path / "ffmpeg" / "bin").mkdir(parents=True, exist_ok=True)
        (tmp_path / "ffmpeg" / "bin" / name).write_bytes(b"x")
    return tmp_path / "ffmpeg"


def test_the_app_is_built_windowed_for_arm64_and_signing_failures_stop_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ffmpeg_dir = fake_ffmpeg_dir(tmp_path)
    work, dist = tmp_path / "work", tmp_path / "dist"
    work.mkdir()
    deno = tmp_path / "venv" / "deno"
    monkeypatch.setattr(build, "find_deno", lambda: deno)
    monkeypatch.setattr(build, "check_macos_ffmpeg", lambda directory: None)
    monkeypatch.setattr(build, "check_secretstorage", lambda *args: None)
    monkeypatch.setattr(build, "check_macos_bundle", lambda app, expected: bundled.append(expected))
    monkeypatch.setattr(build, "check_macos_app", lambda app: None)
    bundled: list[Any] = []
    runs: list[tuple[list[str], dict[str, str] | None]] = []

    def fake_run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        runs.append((command, kwargs.get("env")))
        if "PyInstaller.utils.cliutils.makespec" in command:
            (work / "dubilant.spec").write_text(SPEC)
        else:
            (dist / "dubilant.app").mkdir(parents=True)
            (dist / "dubilant").mkdir()
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(build.subprocess, "run", fake_run)

    app = build.build_macos_app(dist, work, "forbidden", ffmpeg_dir)

    makespec, pyinstaller = runs
    assert app == dist / "dubilant.app"
    for option in ("--onedir", "--windowed"):
        assert option in makespec[0]
    assert makespec[0][makespec[0].index("--target-architecture") + 1] == "arm64"
    assert "--onefile" not in makespec[0]
    assert f"{ffmpeg_dir / 'bin' / 'ffmpeg'}{build.os.pathsep}ffmpeg/bin" in makespec[0]
    assert f"{deno}{build.os.pathsep}deno" in makespec[0]
    assert pyinstaller[1] is not None
    assert pyinstaller[1]["PYINSTALLER_STRICT_BUNDLE_CODESIGN_ERROR"] == "1"
    assert pyinstaller[1]["PYINSTALLER_VERIFY_BUNDLE_SIGNATURE"] == "1"
    assert "version=" in (work / "dubilant.spec").read_text()
    assert not (dist / "dubilant").exists()
    assert bundled == [["ffmpeg/bin/ffmpeg", "ffmpeg/bin/ffprobe", "deno/deno"]]


def test_the_app_needs_the_compiled_ffmpeg_first(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match="compile-ffmpeg"):
        build.build_macos_app(tmp_path / "dist", tmp_path / "work", "ignore", tmp_path)


def test_the_signature_check_fails_the_build(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[list[str]] = []

    def fake_run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append(command)
        return subprocess.CompletedProcess(command, 1, "", "invalid signature")

    monkeypatch.setattr(build.subprocess, "run", fake_run)

    with pytest.raises(SystemExit, match="invalid signature"):
        build.check_macos_signature(tmp_path / "dubilant.app")
    assert calls[0][:4] == ["codesign", "--verify", "--deep", "--strict"]


def test_the_zip_is_made_by_ditto_with_the_app_and_the_notices(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app = tmp_path / "dubilant.app"
    app.mkdir()
    calls: list[tuple[str, ...]] = []
    staged: list[str] = []

    def fake_ditto(*arguments: str | Path) -> None:
        calls.append(tuple(str(argument) for argument in arguments))
        if arguments[0] == "-c":
            folder = Path(arguments[3])
            staged.extend(
                path.relative_to(folder).as_posix() for path in folder.rglob("*") if path.is_file()
            )
            Path(arguments[4]).write_bytes(b"zip")
        else:
            Path(arguments[1]).mkdir()

    monkeypatch.setattr(build, "run_ditto", fake_ditto)

    archive = build.package_macos(app, tmp_path / "release")

    version = build.project_version()
    assert archive == tmp_path / "release" / f"dubilant-{version}-macos-arm64.zip"
    assert calls[1][:3] == ("-c", "-k", "--keepParent")
    for name in (
        "LICENSE",
        "README.md",
        "THIRD_PARTY_NOTICES.md",
        "licenses/LAME-LGPL-2.0.txt",
        "licenses/Opus-LICENSE.txt",
        "licenses/LGPL-2.1.txt",
        "licenses/LGPL-3.0.txt",
    ):
        assert name in staged


def test_the_smoke_test_opens_the_zip_and_checks_what_is_inside(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    zip_path = tmp_path / "dubilant-1.0.0-macos-arm64.zip"
    zip_path.write_bytes(b"zip")
    events: list[str] = []

    def fake_ditto(*arguments: str | Path) -> None:
        assert arguments[:2] == ("-x", "-k")
        (Path(arguments[3]) / "dubilant-1.0.0-macos-arm64" / "dubilant.app").mkdir(parents=True)

    monkeypatch.setattr(build, "run_ditto", fake_ditto)
    monkeypatch.setattr(build, "check_macos_app", lambda app: events.append(f"check {app.name}"))
    monkeypatch.setattr(build, "smoke", lambda path: events.append(f"smoke {path.name}"))

    build.smoke_macos(zip_path)

    assert events == ["check dubilant.app", "smoke dubilant"]


def test_the_smoke_test_refuses_a_zip_without_exactly_one_app(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    zip_path = tmp_path / "a.zip"
    zip_path.write_bytes(b"zip")
    monkeypatch.setattr(build, "run_ditto", lambda *arguments: None)

    with pytest.raises(SystemExit, match="exactly one"):
        build.smoke_macos(zip_path)


def test_the_source_archive_holds_the_verified_sources_and_the_build_recipe(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    downloads = tmp_path / "downloads"
    downloads.mkdir()
    pins = []
    for source in build.macos_sources():
        content = f"source of {source.name}".encode()
        (downloads / source.pin.asset).write_bytes(content)
        pins.append(
            build.MacSource(
                source.name,
                build.FfmpegPin(
                    source.pin.url, source.pin.asset, hashlib.sha256(content).hexdigest()
                ),
                source.directory,
            )
        )
    monkeypatch.setattr(build, "macos_sources", lambda: tuple(pins))

    archive = build.package_ffmpeg_source(downloads, tmp_path / "release")

    assert archive.name == f"dubilant-{build.project_version()}-macos-ffmpeg-source.tar"
    with tarfile.open(archive) as tar_file:
        names = tar_file.getnames()
        member = tar_file.extractfile(f"{archive.stem}/BUILD.txt")
        assert member is not None
        assert b"compile-ffmpeg" in member.read()
    stem = archive.stem
    for source in pins:
        assert f"{stem}/{source.pin.asset}" in names
    assert f"{stem}/packaging/build.py" in names and f"{stem}/packaging/ffmpeg.toml" in names


def test_the_source_archive_is_not_made_from_an_unverified_source(tmp_path: Path) -> None:
    for source in build.macos_sources():
        (tmp_path / source.pin.asset).write_bytes(b"tampered")

    with pytest.raises(SystemExit, match="SHA256 mismatch"):
        build.package_ffmpeg_source(tmp_path, tmp_path / "release")


def test_the_license_texts_for_the_macos_notices_exist() -> None:
    for source, _ in build.MACOS_NOTICE_FILES:
        assert (ROOT / "packaging" / source).read_text(encoding="utf-8").strip()


def test_the_mach_o_markers_are_the_documented_values() -> None:
    assert tomllib  # the pins file is TOML; its keys are checked above
    assert build.MACHO_CPU_TYPES == {0x0100000C: "arm64", 0x01000007: "x86_64"}


def test_compile_ffmpeg_names_the_missing_tools(
    on_macos: None, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(build, "verify_ffmpeg_archive", lambda archive, sha256: None)
    monkeypatch.setattr(build.shutil, "which", lambda tool: None)

    with pytest.raises(SystemExit, match="make, pkg-config") as caught:
        build.compile_ffmpeg(tmp_path, tmp_path / "work", tmp_path / "out")
    # pkg-config is not part of Xcode: the message must say where it comes from.
    message = str(caught.value)
    assert "pkg-config does not" in message and "brew install pkgconf" in message
    assert "Xcode tools" not in message


WORKFLOWS = ROOT / ".github" / "workflows"


def workflow(name: str) -> str:
    return (WORKFLOWS / name).read_text(encoding="utf-8")


def test_ci_builds_macos_only_on_the_explicit_apple_silicon_label() -> None:
    binaries = workflow("build-binaries.yml")
    checks = workflow("checks.yml")

    assert "os: macos-15\n            label: macos-arm64" in binaries
    assert "macos-latest" not in binaries + checks
    assert "macos-26" in checks and "macos-13" not in binaries + checks
    assert 'exe: ".app"' in binaries


def test_the_mac_jobs_and_the_justfile_use_the_python_that_uv_manages() -> None:
    export = 'echo "UV_MANAGED_PYTHON=1" >> "$GITHUB_ENV"'
    binaries = workflow("build-binaries.yml")
    managed = binaries.split("Use the Python that uv manages (macOS)", 1)[1].split("- name:", 1)[0]
    assert "if: runner.os == 'macOS'\n" in managed and export in managed
    assert binaries.index("uv manages") < binaries.index("uv sync")

    # Both macOS test jobs (macos-26 and its macos-15 fallback) only run on a Mac, so no `if`.
    checks = workflow("checks.yml")
    steps = checks.split("Use the Python that uv manages")[1:]
    assert len(steps) == 2
    for step in steps:
        assert export in step.split("- name:", 1)[0]
        assert step.index("uv sync") > 0
    justfile = (ROOT / "Justfile").read_text(encoding="utf-8")
    assert 'export UV_MANAGED_PYTHON := if os() == "macos" { "1" } else {' in justfile


def test_macos_tests_fall_back_to_macos_15_only_when_macos_26_never_starts() -> None:
    checks = workflow("checks.yml")
    first = checks.split("\n  tests-macos-26:\n", 1)[1].split("\n  tests-macos-15:\n", 1)[0]
    second = checks.split("\n  tests-macos-15:\n", 1)[1].split("\n  tests-macos:\n", 1)[0]
    gate = checks.split("\n  tests-macos:\n", 1)[1].split("\n  quality:\n", 1)[0]

    assert "runs-on: macos-26" in first and "continue-on-error: true" in first
    assert 'echo "started=true" >> "$GITHUB_OUTPUT"' in first
    assert 'echo "passed=true" >> "$GITHUB_OUTPUT"' in first
    # The started note comes before any step that can fail, the passed note after the tests.
    assert first.index("started=true") < first.index("actions/checkout")
    assert first.index("uv run pytest") < first.index("passed=true")

    # The fallback runs on macos-15 and only when macos-26 never began (a real failure stays red).
    assert "runs-on: macos-15" in second and "needs: tests-macos-26" in second
    assert "needs.tests-macos-26.outputs.started != 'true'" in second
    assert "!cancelled()" in second

    # The single check other jobs depend on fails when macos-26 ran and failed.
    assert "if: ${{ always() }}" in gate and "needs: [tests-macos-26, tests-macos-15]" in gate
    assert gate.index('"$STARTED_26" = "true"') < gate.index('"$RESULT_15" = "success"')
    assert "exit 1" in gate
    assert "macos-latest" not in checks and "macos-15-intel" not in checks


def test_ci_compiles_ffmpeg_before_building_the_app_and_never_uses_the_secret_library() -> None:
    binaries = workflow("build-binaries.yml")

    assert binaries.index("build.py fetch-ffmpeg") < binaries.index("build.py compile-ffmpeg")
    assert binaries.index("build.py compile-ffmpeg") < binaries.index("build.py build ")
    macos_entry = binaries.split("os: macos-15", 1)[1].split("defaults:", 1)[0]
    assert "secretstorage: forbidden" in macos_entry


def test_ci_tests_the_final_macos_zip_and_ships_the_ffmpeg_source() -> None:
    binaries = workflow("build-binaries.yml")

    package = binaries.index("build.py package ")
    assert package < binaries.index('-macos-arm64.zip"')
    assert "build.py package-ffmpeg-source" in binaries
    smoke = binaries.split("- name: Smoke test (offline)", 1)[1].split("- name:", 1)[0]
    assert "runner.os != 'macOS'" in smoke


def test_the_release_covers_the_macos_files_and_their_checksums() -> None:
    binaries = workflow("build-binaries.yml")
    release = workflow("release.yml")

    for text in (binaries, release):
        assert "macos-arm64.zip" in text and "macos-ffmpeg-source.tar" in text
    assert 'test "$(ls | wc -l)" = 4' in binaries
    assert binaries.count("macos-ffmpeg-source.tar") >= 2


def test_every_action_is_still_a_pinned_sha_of_the_four_known_ones() -> None:
    known = {
        "actions/checkout": "3d3c42e5aac5ba805825da76410c181273ba90b1",
        "astral-sh/setup-uv": "36300bab3f61b84e19f32b6bd26b7897f3c7e951",
        "actions/upload-artifact": "cf430e030ddbb5b0abf93d22962f4752f3646cd9",
        "actions/download-artifact": "9000827ccba6bdab643e8b6fd33ac0654aef8333",
    }
    for path in ("checks.yml", "build-binaries.yml", "release.yml"):
        for line in workflow(path).splitlines():
            if line.strip().startswith(("- uses:", "uses:")) and "@" in line:
                name, _, reference = line.split("uses:")[1].strip().partition("@")
                if not name.startswith("./"):
                    assert known[name] == reference.split()[0], line
