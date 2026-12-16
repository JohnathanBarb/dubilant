"""The window driven through its own widgets, with fake services and a withdrawn Tk root.

These tests need Tkinter and a display. Without them they are skipped, unless
DUBILANT_REQUIRE_GUI_TESTS=1 (set on CI), where either one missing is a failure.
"""

import contextlib
import gc
import os
import threading
import warnings
from collections.abc import Callable, Iterator
from pathlib import Path
from time import monotonic, sleep

import pytest

# Some Python installations have no Tkinter (Fedora needs python3-tkinter).
if os.environ.get("DUBILANT_REQUIRE_GUI_TESTS") != "1":
    pytest.importorskip("tkinter")

import tkinter
import tkinter.font
import tkinter.ttk

from dubilant.application.browser_cookies import BrowserAvailability, BrowserCookiesConfig
from dubilant.application.browser_use_cases import ListBrowsers
from dubilant.application.ports import CancelSignal, ProgressCallback
from dubilant.application.use_cases import DownloadVideo, InspectMedia, ListFormats
from dubilant.domain.errors import DownloadCancelled, DubilantError, OutputDirectoryError
from dubilant.domain.models import (
    DownloadProgress,
    DownloadRequest,
    DownloadResult,
    MediaFormat,
    MediaInfo,
)
from dubilant.presentation.bootstrap import Services
from dubilant.presentation.gui import fonts, texts, window
from dubilant.presentation.gui.window import MainWindow, TkDialogs

pytestmark = pytest.mark.gui

URL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
HALF_WAY = DownloadProgress(
    percentage=62.0,
    downloaded_bytes=14_000_000,
    total_bytes=23_000_000,
    speed_bytes_per_second=2_100_000,
    eta_seconds=5,
)


class FakeDownloader:
    """Stands for the adapter; 'release' lets each test decide when an operation ends."""

    def __init__(self) -> None:
        self.error: Exception | None = None
        self.release = threading.Event()
        self.release.set()
        self.progress = HALF_WAY
        # After a cancel request: 'cancelled' tells it was seen, 'cleanup' lets it finish.
        self.cancelled = threading.Event()
        self.cleanup = threading.Event()
        self.cleanup.set()
        self.cancel_error: DubilantError = DownloadCancelled("The download was cancelled.")
        self.uploader: str | None = None
        self.file_name = "video.mp4"
        self.requests: list[DownloadRequest] = []

    def inspect(self, url: str) -> MediaInfo:
        self.release.wait(5)
        if self.error is not None:
            raise self.error
        return MediaInfo(
            title="A video\x1b[2J",
            extractor="youtube",
            duration_seconds=61,
            uploader=self.uploader,
            formats=(MediaFormat(format_id="22", extension="mp4", resolution="1280x720"),),
        )

    def list_formats(self, url: str) -> tuple[MediaFormat, ...]:
        return ()

    def download(
        self,
        request: DownloadRequest,
        progress: ProgressCallback | None = None,
        cancel: CancelSignal | None = None,
    ) -> DownloadResult:
        self.requests.append(request)
        if progress is not None:
            progress(self.progress)
        deadline = monotonic() + 5
        while not self.release.wait(0.01) and monotonic() < deadline:
            if cancel is not None and cancel.is_set():
                self.cancelled.set()
                self.cleanup.wait(30)
                raise self.cancel_error
        if self.error is not None:
            raise self.error
        return DownloadResult(path=request.output_dir / self.file_name)

    def list_browsers(self) -> tuple[BrowserAvailability, ...]:
        return (
            BrowserAvailability(
                identifier="firefox", application_detected=True, default_profile_found=True
            ),
        )


class FakeDialogs:
    def __init__(self) -> None:
        self.answer = False
        self.folder: str | None = None
        self.questions: list[str] = []
        self.informed: list[str] = []

    def confirm(self, title: str, question: str) -> bool:
        self.questions.append(question)
        return self.answer

    def choose_folder(self, initial: str) -> str | None:
        return self.folder

    def inform(self, title: str, text: str) -> None:
        self.informed.append(text)


class Harness:
    def __init__(self, root: tkinter.Tk, folder: Path) -> None:
        self.root = root
        self.downloader = FakeDownloader()
        self.dialogs = FakeDialogs()
        self.cookies: list[BrowserCookiesConfig | None] = []
        self.window = MainWindow(root, self.services, folder, self.dialogs)
        self.wait_until(self.idle)

    def services(self, browser_cookies: BrowserCookiesConfig | None = None) -> Services:
        self.cookies.append(browser_cookies)
        return Services(
            inspect_media=InspectMedia(self.downloader),
            list_formats=ListFormats(self.downloader),
            download_video=DownloadVideo(self.downloader),
            list_browsers=ListBrowsers(self.downloader),
        )

    def idle(self) -> bool:
        """The window has handled the end of the last operation."""
        # The worker stops being busy and the window handles the answer in one poll.
        return not self.window.busy

    def wait_until(self, done: Callable[[], bool]) -> None:
        deadline = monotonic() + 5
        while not done():
            assert monotonic() < deadline, "the window did not reach the expected state"
            self.root.update()
            sleep(0.01)

    def run_for(self, seconds: float) -> None:
        """Let the window poll for a while."""
        end = monotonic() + seconds
        self.wait_until(lambda: monotonic() >= end)

    def destroyed(self) -> bool:
        try:
            return not self.root.winfo_exists()
        except tkinter.TclError:
            return True

    def inspect(self) -> None:
        self.window.url_var.set(f"  {URL} ")
        self.window.details_button.invoke()

    def download(self) -> None:
        self.window.url_var.set(URL)
        self.window.download_button.invoke()


def start_tk() -> tkinter.Tk:
    """Create a Tk interpreter, trying again where the window tests are mandatory.

    On the Windows CI runner Tk now and then fails to read one of its own script files
    while starting, although the file is there and other tests start Tk normally.
    """
    attempts = 3 if os.environ.get("DUBILANT_REQUIRE_GUI_TESTS") == "1" else 1
    for _ in range(attempts - 1):
        try:
            return tkinter.Tk()
        except tkinter.TclError as error:
            warnings.warn(f"Tk did not start, trying again: {error}", stacklevel=2)
            sleep(0.5)
    return tkinter.Tk()


@pytest.fixture
def root() -> Iterator[tkinter.Tk]:
    # Tk variables of an earlier window must be finalized here, not on a worker thread.
    gc.collect()
    try:
        tk_root = start_tk()
    except tkinter.TclError as error:
        if os.environ.get("DUBILANT_REQUIRE_GUI_TESTS") == "1":
            pytest.fail(f"Tk could not start (the window tests need a display): {error}")
        pytest.skip(f"No display: {error}")
    tk_root.withdraw()
    yield tk_root
    with contextlib.suppress(tkinter.TclError):
        tk_root.destroy()


@pytest.fixture
def app(root: tkinter.Tk, tmp_path: Path) -> Iterator[Harness]:
    harness = Harness(root, tmp_path)
    yield harness
    harness.downloader.release.set()
    harness.downloader.cleanup.set()


def default_font(root: tkinter.Tk) -> tuple[str, int]:
    named = tkinter.font.nametofont("TkDefaultFont", root=root)
    return str(named.cget("family")), int(named.cget("size"))


def test_bitmap_fallback_is_replaced_and_sizes_follow_the_desktop(
    root: tkinter.Tk, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(fonts, "_uses_bitmap_fallback", lambda root: True)
    monkeypatch.setattr(fonts, "_first_scalable", lambda root, families: families[0])
    # A desktop at 200 %, whatever the DPI of this display.
    monkeypatch.setattr(fonts, "STANDARD_DPI", root.winfo_fpixels("1i") / 2)

    harness = Harness(root, tmp_path)

    assert default_font(root) == ("liberation sans", fonts.TEXT_POINTS)
    width, height = window.MINIMUM_SIZE
    assert root.minsize() == (
        min(width * 2, root.winfo_screenwidth()),
        min(height * 2, root.winfo_screenheight()),
    )
    assert int(harness.window.format_table.column("0", "width")) == 220
    line = tkinter.font.nametofont("TkDefaultFont", root=root).metrics("linespace")
    assert int(str(tkinter.ttk.Style(root).lookup("Treeview", "rowheight"))) == line + 8


@pytest.mark.parametrize(("fallback", "family"), [(False, "liberation sans"), (True, None)])
def test_fonts_are_left_alone_without_a_fallback_or_a_replacement(
    root: tkinter.Tk, monkeypatch: pytest.MonkeyPatch, fallback: bool, family: str | None
) -> None:
    monkeypatch.setattr(fonts, "_uses_bitmap_fallback", lambda root: fallback)
    monkeypatch.setattr(fonts, "_first_scalable", lambda root, families: family)
    before = default_font(root)

    assert fonts.use_readable_fonts(root) == 1.0
    assert default_font(root) == before


def test_browser_list_starts_with_none_selected(app: Harness) -> None:
    assert app.window.browser_box.get() == texts.NO_BROWSER
    assert len(app.window.browser_box.cget("values")) == 2
    assert app.window.status_var.get() == texts.STATUS_READY
    assert app.cookies == [None]


def test_details_are_shown_and_escaped(app: Harness) -> None:
    app.inspect()
    app.wait_until(app.idle)

    assert app.window.info_vars[0].get() == "A video\\x1b[2J"
    assert app.window.info_vars[2].get() == "1:01"
    assert len(app.window.format_table.get_children()) == 1
    assert app.window.status_var.get() == texts.STATUS_INSPECTED
    assert app.cookies[-1] is None


def test_chosen_browser_is_used_for_the_next_operation(app: Harness) -> None:
    app.window.browser_box.current(1)
    app.inspect()
    app.wait_until(app.idle)

    assert app.cookies[-1] == BrowserCookiesConfig(browser="firefox")


def test_download_shows_progress_then_the_file(app: Harness, tmp_path: Path) -> None:
    app.downloader.release.clear()
    app.window.quality_var.set("720p")
    app.download()
    app.wait_until(lambda: "62%" in app.window.progress_var.get())

    assert float(str(app.window.progress_bar.cget("value"))) == 62.0
    assert app.window.download_button.instate(["disabled"])
    assert app.window.details_button.instate(["disabled"])
    assert not app.window.cancel_button.instate(["disabled"])

    app.downloader.release.set()
    app.wait_until(app.idle)

    assert app.window.status_var.get() == texts.STATUS_DONE
    assert app.window.path_var.get() == str(tmp_path / "video.mp4")
    assert app.downloader.requests[0].quality == "720p"
    assert not app.downloader.requests[0].audio_only
    assert not app.window.download_button.instate(["disabled"])


def test_text_from_the_site_is_escaped_in_the_author_and_the_path(
    app: Harness, tmp_path: Path
) -> None:
    app.downloader.uploader = "Some\u202eone\x07"
    app.inspect()
    app.wait_until(app.idle)

    assert app.window.info_vars[3].get() == "Some\\u202eone\\x07"

    app.downloader.file_name = "video\u200b\u202e.mp4"
    app.download()
    app.wait_until(app.idle)

    assert app.window.path_var.get() == str(tmp_path / "video\\u200b\\u202e.mp4")


def test_only_the_listed_audio_formats_can_be_chosen(app: Harness) -> None:
    app.window.mode_var.set("audio")
    app.window._apply_mode()

    assert str(app.window.audio_box.cget("state")) == "readonly"
    assert tuple(app.window.audio_box.cget("values")) == ("mp3", "m4a", "opus", "flac", "wav")


def test_audio_mode_enables_the_format_and_sends_it(app: Harness) -> None:
    assert str(app.window.audio_box.cget("state")) == "disabled"

    app.window.mode_var.set("audio")
    app.window._apply_mode()
    app.window.audio_var.set("flac")
    app.download()
    app.wait_until(app.idle)

    assert str(app.window.audio_box.cget("state")) == "readonly"
    assert app.downloader.requests[0].audio_only
    assert app.downloader.requests[0].audio_format == "flac"
    assert app.downloader.requests[0].quality == "best"


@pytest.mark.parametrize(
    ("mode", "status"),
    [("video", texts.STATUS_MERGING), ("audio", texts.STATUS_CONVERTING)],
)
def test_full_percentage_means_finalizing(app: Harness, mode: str, status: str) -> None:
    app.downloader.release.clear()
    app.downloader.progress = DownloadProgress(percentage=100.0)
    app.window.mode_var.set(mode)
    app.download()
    app.wait_until(lambda: app.window.status_var.get() == status)

    assert str(app.window.progress_bar.cget("mode")) == "indeterminate"
    app.window.cancel_button.invoke()
    assert app.window.status_var.get() == texts.STATUS_CANCELLING_AFTER_FFMPEG


def test_cancelling_a_download(app: Harness) -> None:
    app.downloader.release.clear()
    app.download()
    app.wait_until(lambda: app.window.progress_var.get() != "")

    app.window.cancel_button.invoke()
    assert app.window.status_var.get() == texts.STATUS_CANCELLING
    app.wait_until(app.idle)

    message = texts.ERROR_MESSAGES[DownloadCancelled]
    assert app.window.status_var.get() == f"Status: {message}"
    assert app.window.error_dialog is None
    assert app.window.progress_var.get() == ""
    assert float(str(app.window.progress_bar.cget("value"))) == 0
    assert app.window.path_var.get() == ""
    assert not app.window.download_button.instate(["disabled"])


def test_cancelling_an_inspection_discards_the_late_answer(app: Harness) -> None:
    app.downloader.release.clear()
    app.inspect()
    app.window.cancel_button.invoke()

    assert app.window.status_var.get() == texts.STATUS_INSPECTION_CANCELLED
    assert not app.window.details_button.instate(["disabled"])
    app.downloader.release.set()
    deadline = monotonic() + 0.4
    app.wait_until(lambda: monotonic() >= deadline)

    assert app.window.info_vars[0].get() == ""
    assert app.window.status_var.get() == texts.STATUS_INSPECTION_CANCELLED


def test_a_cancel_that_leaves_files_behind_is_reported(app: Harness) -> None:
    app.downloader.release.clear()
    app.downloader.cancel_error = OutputDirectoryError("could not be removed")
    app.download()
    app.window.cancel_button.invoke()
    app.wait_until(app.idle)

    assert app.window.error_message == texts.ERROR_MESSAGES[OutputDirectoryError]
    assert app.window.error_dialog is not None


@pytest.mark.parametrize(
    "error_class",
    # A cancelled download gets no dialog; see test_cancelling_a_download.
    [cls for cls in texts.ERROR_MESSAGES if cls is not DownloadCancelled],
    ids=lambda cls: cls.__name__,
)
def test_each_error_is_shown_with_its_message(
    app: Harness, error_class: type[DubilantError]
) -> None:
    app.downloader.error = error_class("original \x1b detail")
    app.inspect()
    app.wait_until(app.idle)

    message = texts.ERROR_MESSAGES[error_class]
    assert app.window.status_var.get() == f"Status: {message}"
    assert app.window.error_message == message
    assert app.window.error_details == "original \\x1b detail"
    assert app.window.error_dialog is not None
    assert app.window.error_dialog.winfo_exists()


def test_unexpected_error_leaves_the_window_usable(app: Harness) -> None:
    app.downloader.error = KeyError("boom")
    app.inspect()
    app.wait_until(app.idle)

    assert app.window.error_message == texts.UNEXPECTED_ERROR
    assert not app.window.details_button.instate(["disabled"])


def test_empty_folder_is_refused_before_downloading(app: Harness) -> None:
    app.window.folder_var.set("  ")
    app.download()
    app.wait_until(app.idle)

    assert app.downloader.requests == []
    assert app.window.error_details == "No output folder was chosen."


def test_folder_picker_and_browser_help(app: Harness, tmp_path: Path) -> None:
    app.window.choose_folder()
    assert app.window.folder_var.get() == str(tmp_path)

    app.dialogs.folder = str(tmp_path / "elsewhere")
    app.window.choose_folder()
    app.window.show_help()

    assert app.window.folder_var.get() == str(tmp_path / "elsewhere")
    assert app.dialogs.informed == [texts.BROWSER_HELP]


def test_closing_an_idle_window_asks_nothing(app: Harness) -> None:
    app.window.close()

    assert app.destroyed()
    assert app.dialogs.questions == []


def test_closing_during_a_download_can_be_declined(app: Harness) -> None:
    app.downloader.release.clear()
    app.download()
    app.window.close()

    assert not app.destroyed()
    assert app.window.busy
    assert app.dialogs.questions == [texts.QUIT_QUESTION]


def test_closing_during_a_download_cancels_it_first(app: Harness) -> None:
    app.downloader.release.clear()
    app.dialogs.answer = True
    app.download()
    app.wait_until(lambda: app.window.progress_var.get() != "")
    app.window.close()

    app.wait_until(app.destroyed)
    assert app.window.error_dialog is None


def close_during_download(app: Harness, monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Close a shown window whose download takes long to clean up; return the window's clock."""
    now = [0.0]
    monkeypatch.setattr(window, "monotonic", lambda: now[0])
    app.downloader.release.clear()
    app.downloader.cleanup.clear()
    app.dialogs.answer = True
    app.root.deiconify()
    app.download()
    app.wait_until(lambda: app.window.progress_var.get() != "")
    app.window.close()
    return now


def test_closing_hides_the_window_at_once_and_waits_for_the_cleanup(
    app: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = close_during_download(app, monkeypatch)

    assert app.root.state() == "withdrawn"
    assert app.downloader.cancelled.wait(2), "the download was not told to stop"
    now[0] = 59.0
    app.run_for(0.3)
    assert not app.destroyed()

    app.downloader.cleanup.set()
    app.wait_until(app.destroyed)


def test_closing_gives_up_after_a_minute(app: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    now = close_during_download(app, monkeypatch)

    now[0] = 60.0
    app.wait_until(app.destroyed)


def test_a_closed_window_shows_no_error(app: Harness, monkeypatch: pytest.MonkeyPatch) -> None:
    app.downloader.cancel_error = OutputDirectoryError("could not be removed")
    close_during_download(app, monkeypatch)

    app.downloader.cleanup.set()
    app.wait_until(app.destroyed)

    assert app.window.error_dialog is None


def test_the_link_field_has_a_menu_to_cut_copy_and_paste(app: Harness) -> None:
    menu = app.window.link_menu
    last = menu.index("end")
    assert last == 2
    labels = [menu.entrycget(index, "label") for index in range(3)]
    assert labels == ["Recortar", "Copiar", "Colar"]
    assert app.window.url_entry.bind("<Button-3>")

    app.root.clipboard_clear()
    app.root.clipboard_append(URL)
    menu.invoke(2)
    app.root.update()
    assert app.window.url_var.get() == URL

    app.window.url_entry.selection_range(0, "end")
    app.root.clipboard_clear()
    menu.invoke(0)
    app.root.update()
    assert app.window.url_var.get() == ""
    assert app.root.clipboard_get() == URL

    app.window.url_var.set("abc")
    app.window.url_entry.selection_range(0, "end")
    menu.invoke(1)
    app.root.update()
    assert app.root.clipboard_get() == "abc"
    assert app.window.url_var.get() == "abc"


def test_on_a_mac_quitting_goes_through_the_confirmation(
    root: tkinter.Tk, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(window, "_is_aqua", lambda root: True)
    harness = Harness(root, tmp_path)
    harness.downloader.release.clear()
    harness.download()
    harness.wait_until(lambda: harness.window.progress_var.get() != "")

    # What Tk calls for Cmd+Q, the application menu and the Dock.
    root.tk.call(window.MAC_QUIT_COMMAND)

    assert harness.dialogs.questions == [texts.QUIT_QUESTION]
    assert not harness.destroyed()
    harness.downloader.release.set()
    harness.downloader.cleanup.set()


def test_on_a_mac_control_click_opens_the_link_menu(
    root: tkinter.Tk, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(window, "_is_aqua", lambda root: True)
    harness = Harness(root, tmp_path)
    popups: list[tuple[int, int]] = []
    monkeypatch.setattr(
        harness.window.link_menu, "tk_popup", lambda x, y: popups.append((x, y)), raising=False
    )
    root.deiconify()
    root.update()

    harness.window.url_entry.event_generate("<Control-Button-1>", x=3, y=3)

    assert len(popups) == 1
    assert harness.window.url_entry.bind("<Control-Button-1>")


def test_quit_and_control_click_are_left_alone_on_the_other_systems(
    root: tkinter.Tk, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Also true on a real Mac, where this test pretends to be another system.
    monkeypatch.setattr(window, "_is_aqua", lambda root: False)
    harness = Harness(root, tmp_path)

    assert not root.tk.call("info", "commands", window.MAC_QUIT_COMMAND)
    assert not harness.window.url_entry.bind("<Control-Button-1>")


def test_tk_dialogs_are_in_portuguese(root: tkinter.Tk) -> None:
    TkDialogs(root)

    def translated(source: str) -> str:
        return str(root.tk.call("namespace", "eval", "::tk", ("::msgcat::mc", source)))

    assert translated("&Yes") == "&Sim"
    assert translated("&Cancel") == "&Cancelar"
    assert translated("&Directory:") == "&Pasta:"
    missing = 'Directory "%1$s" does not exist.'
    assert translated(missing) == 'A pasta "%1$s" não existe.'
