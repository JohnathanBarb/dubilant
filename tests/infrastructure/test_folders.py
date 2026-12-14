from pathlib import Path

import pytest

from dubilant.infrastructure.system.folders import default_download_directory


def test_default_folder_is_downloads_when_it_exists_else_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Path, "home", lambda: tmp_path)

    assert default_download_directory() == tmp_path
    (tmp_path / "Downloads").mkdir()
    assert default_download_directory() == tmp_path / "Downloads"
