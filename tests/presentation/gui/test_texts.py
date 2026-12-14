import ast
from pathlib import Path

import pytest

from dubilant.domain.errors import DownloadFailed, DubilantError, OutputAlreadyExists
from dubilant.domain.models import DownloadProgress, MediaFormat, MediaInfo
from dubilant.presentation.gui import texts

GUI_DIR = Path(__file__).resolve().parents[3] / "src" / "dubilant" / "presentation" / "gui"


def error_classes(base: type[DubilantError] = DubilantError) -> list[type[DubilantError]]:
    found: list[type[DubilantError]] = []
    for subclass in base.__subclasses__():
        if subclass.__module__.startswith("dubilant."):
            found.extend((subclass, *error_classes(subclass)))
    return found


@pytest.mark.parametrize("error_class", error_classes(), ids=lambda cls: cls.__name__)
def test_every_error_class_has_its_own_message(error_class: type[DubilantError]) -> None:
    assert error_class in texts.ERROR_MESSAGES
    assert texts.error_message(error_class("x")) == texts.ERROR_MESSAGES[error_class]


def test_unknown_errors_get_the_generic_and_unexpected_messages() -> None:
    class NewError(DubilantError):
        pass

    class SpecialDownloadFailed(DownloadFailed):
        pass

    assert texts.error_message(NewError("x")) == "Não foi possível concluir a operação."
    assert texts.error_message(SpecialDownloadFailed("x")) == texts.ERROR_MESSAGES[DownloadFailed]
    assert texts.describe_error(KeyError("k")) == ("Erro inesperado", "KeyError: 'k'")


def test_error_details_are_escaped() -> None:
    message, details = texts.describe_error(OutputAlreadyExists("file \x1b[2J‮"))

    assert message == "Esse arquivo já existe na pasta e não foi alterado."
    assert details == "file \\x1b[2J\\u202e"


def test_progress_text_uses_brazilian_numbers() -> None:
    progress = DownloadProgress(
        percentage=62.4,
        downloaded_bytes=14_000_000,
        total_bytes=23_000_000,
        speed_bytes_per_second=2_100_000,
        eta_seconds=5,
    )

    assert texts.progress_text(progress) == "62% · 2,1 MB/s · 14,0 MB de 23,0 MB · faltam 5 s"
    assert texts.progress_text(DownloadProgress(downloaded_bytes=1500)) == "1,5 KB baixados"
    assert texts.progress_text(DownloadProgress()) == ""
    assert texts.remaining_text(125) == "faltam 2 min 5 s"
    assert texts.remaining_text(3720) == "faltam 1 h 2 min"


def test_metadata_is_escaped_and_missing_values_are_named() -> None:
    media = MediaInfo(title="a\nb", extractor="You\x00Tube")

    assert texts.media_values(media) == (
        "a\\x0ab",
        "You\\x00Tube",
        "Desconhecida",
        "Desconhecido",
        "Desconhecida",
    )
    row = texts.format_row(MediaFormat(format_id="1\x07", filesize_bytes=2_500_000))
    assert row == ("1\\x07", "?", "?", "?", "?", "2,5 MB")


def imported_modules(source: Path) -> set[str]:
    modules: set[str] = set()
    for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            assert node.level == 0, f"{source.name} uses a relative import"
            modules.update(f"{node.module}.{alias.name}" for alias in node.names)
    return modules


def test_the_window_keeps_to_its_layer() -> None:
    forbidden = ("yt_dlp", "typer", "dubilant.infrastructure", "subprocess")
    for source in sorted(GUI_DIR.glob("*.py")):
        modules = imported_modules(source)
        assert not [name for name in modules if name.startswith(forbidden)], source.name
        if source.name in {"worker.py", "texts.py"}:
            assert not [name for name in modules if "tkinter" in name], source.name


def test_tkinter_is_imported_only_by_the_window_package() -> None:
    package = GUI_DIR.parents[1]
    for source in sorted(package.rglob("*.py")):
        if GUI_DIR not in source.parents:
            modules = imported_modules(source)
            assert not [name for name in modules if "tkinter" in name], source.name
