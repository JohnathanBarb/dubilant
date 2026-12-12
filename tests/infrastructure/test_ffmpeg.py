import sys
from pathlib import Path

import pytest

from dubilant.infrastructure.media import ffmpeg

NAME = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"


def freeze(monkeypatch: pytest.MonkeyPatch, bundle_root: Path) -> None:
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(bundle_root), raising=False)


def make_bundled_ffmpeg(bundle_root: Path) -> Path:
    executable = bundle_root / "ffmpeg" / "bin" / NAME
    executable.parent.mkdir(parents=True)
    executable.write_bytes(b"")
    return executable


def test_frozen_program_prefers_its_bundled_ffmpeg(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    bundled = make_bundled_ffmpeg(tmp_path)
    freeze(monkeypatch, tmp_path)
    monkeypatch.setattr(ffmpeg, "which", lambda name: "/usr/bin/ffmpeg")

    assert ffmpeg.find_bundled_ffmpeg() == bundled
    assert ffmpeg.find_ffmpeg() == bundled


def test_frozen_program_without_bundled_ffmpeg_falls_back_to_path(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    freeze(monkeypatch, tmp_path)
    monkeypatch.setattr(ffmpeg, "which", lambda name: "/usr/bin/ffmpeg")

    assert ffmpeg.find_bundled_ffmpeg() is None
    assert ffmpeg.find_ffmpeg() == Path("/usr/bin/ffmpeg")


def test_source_install_uses_only_path(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    make_bundled_ffmpeg(tmp_path)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)
    monkeypatch.delattr(sys, "frozen", raising=False)
    monkeypatch.setattr(ffmpeg, "which", lambda name: None)

    assert ffmpeg.find_bundled_ffmpeg() is None
    assert ffmpeg.find_ffmpeg() is None
