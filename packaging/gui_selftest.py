"""Offline proof, run inside the frozen executable, that Tk loads and the window builds.

The services are fakes: nothing reads a browser, opens a link or writes a file.
"""

import tkinter
from pathlib import Path
from time import monotonic, sleep

from dubilant.application.browser_cookies import BrowserAvailability, BrowserCookiesConfig
from dubilant.application.browser_use_cases import ListBrowsers
from dubilant.application.ports import CancelSignal, ProgressCallback
from dubilant.application.use_cases import DownloadVideo, InspectMedia, ListFormats
from dubilant.domain.models import DownloadRequest, DownloadResult, MediaFormat, MediaInfo
from dubilant.presentation.bootstrap import Services
from dubilant.presentation.gui import texts
from dubilant.presentation.gui.window import MainWindow

TIMEOUT_SECONDS = 30


class _OfflineDownloader:
    def inspect(self, url: str) -> MediaInfo:
        raise RuntimeError("the self-test opens no link")

    def list_formats(self, url: str) -> tuple[MediaFormat, ...]:
        raise RuntimeError("the self-test opens no link")

    def download(
        self,
        request: DownloadRequest,
        progress: ProgressCallback | None = None,
        cancel: CancelSignal | None = None,
    ) -> DownloadResult:
        raise RuntimeError("the self-test downloads nothing")

    def list_browsers(self) -> tuple[BrowserAvailability, ...]:
        return ()


def _services(browser_cookies: BrowserCookiesConfig | None = None) -> Services:
    downloader = _OfflineDownloader()
    return Services(
        inspect_media=InspectMedia(downloader),
        list_formats=ListFormats(downloader),
        download_video=DownloadVideo(downloader),
        list_browsers=ListBrowsers(downloader),
    )


def run() -> int:
    """Raise, and so exit non-zero, as soon as one check fails."""
    root = tkinter.Tk()
    root.withdraw()
    window = MainWindow(root, _services, Path.home())
    deadline = monotonic() + TIMEOUT_SECONDS
    while window.busy:
        if monotonic() > deadline:
            raise RuntimeError("the window never finished listing the browsers")
        root.update()
        sleep(0.01)
    root.update()
    if window.status_var.get() != texts.STATUS_READY:
        raise RuntimeError(f"unexpected status: {window.status_var.get()}")
    version = root.tk.call("info", "patchlevel")
    window.destroy()
    print(f"Tk {version} built the window")
    print("GUI self-test passed")
    return 0
