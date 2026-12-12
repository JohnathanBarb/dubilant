import sys
from pathlib import Path

import pytest

from dubilant.infrastructure.downloaders.yt_dlp_adapter import YtDlpVideoDownloader
from dubilant.infrastructure.system.deno import bundled_deno_path

NAME = "deno.exe" if sys.platform == "win32" else "deno"


@pytest.mark.parametrize("present", [True, False])
def test_frozen_program_always_names_its_own_deno(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, present: bool
) -> None:
    deno = tmp_path / "deno" / NAME
    if present:
        deno.parent.mkdir()
        deno.write_bytes(b"")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)

    options = YtDlpVideoDownloader()._base_options()

    assert bundled_deno_path() == deno
    assert options["js_runtimes"] == {"deno": {"path": str(deno)}}
    assert "remote_components" not in options


def test_source_install_leaves_the_runtime_choice_to_yt_dlp(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delattr(sys, "frozen", raising=False)

    options = YtDlpVideoDownloader()._base_options()

    assert bundled_deno_path() is None
    assert "js_runtimes" not in options
    assert "remote_components" not in options
