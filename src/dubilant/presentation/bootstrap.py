"""Composition root wiring application use cases to infrastructure adapters."""

from dataclasses import dataclass
from pathlib import Path

from dubilant.application.browser_cookies import BrowserCookiesConfig
from dubilant.application.browser_use_cases import ListBrowsers
from dubilant.application.use_cases import DownloadVideo, InspectMedia, ListFormats
from dubilant.infrastructure.downloaders.yt_dlp_adapter import YtDlpVideoDownloader
from dubilant.infrastructure.system.folders import default_download_directory


@dataclass(frozen=True, slots=True)
class Services:
    """Application services used by the presentation layer."""

    inspect_media: InspectMedia
    list_formats: ListFormats
    download_video: DownloadVideo
    list_browsers: ListBrowsers


def build_services(browser_cookies: BrowserCookiesConfig | None = None) -> Services:
    """Create one set of application use cases and infrastructure adapters."""
    downloader = YtDlpVideoDownloader(browser_cookies=browser_cookies)
    return Services(
        inspect_media=InspectMedia(downloader),
        list_formats=ListFormats(downloader),
        download_video=DownloadVideo(downloader),
        list_browsers=ListBrowsers(downloader),
    )


def default_output_directory() -> Path:
    """Where the window saves when the user chose no other folder."""
    return default_download_directory()
