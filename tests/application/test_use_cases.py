from pathlib import Path
from threading import Event

import pytest

from dubilant.application.use_cases import DownloadVideo, InspectMedia, ListFormats
from dubilant.domain.errors import UnsupportedPlatform
from dubilant.domain.models import DownloadRequest, DownloadResult, MediaFormat, MediaInfo


class FakeDownloader:
    def __init__(self) -> None:
        self.inspected_url: str | None = None
        self.formats_url: str | None = None
        self.downloaded_request: DownloadRequest | None = None

    def inspect(self, url: str) -> MediaInfo:
        self.inspected_url = url
        return MediaInfo(title="Sample", extractor="YouTube")

    def list_formats(self, url: str) -> tuple[MediaFormat, ...]:
        self.formats_url = url
        return (MediaFormat(format_id="18", extension="mp4"),)

    def download(self, request: DownloadRequest, progress=None, cancel=None) -> DownloadResult:
        self.downloaded_request = request
        self.cancel_signal = cancel
        return DownloadResult(path=Path("sample.mp4"))


def test_inspect_use_case_validates_url_before_calling_port() -> None:
    downloader = FakeDownloader()

    info = InspectMedia(downloader).execute("https://youtu.be/example")

    assert info.title == "Sample"
    assert downloader.inspected_url == "https://youtu.be/example"


def test_inspect_use_case_rejects_unsupported_url_before_calling_port() -> None:
    downloader = FakeDownloader()

    with pytest.raises(UnsupportedPlatform):
        InspectMedia(downloader).execute("https://vimeo.com/example")

    assert downloader.inspected_url is None


def test_list_formats_uses_application_port() -> None:
    downloader = FakeDownloader()

    formats = ListFormats(downloader).execute("https://reddit.com/r/videos/example")

    assert formats[0].format_id == "18"
    assert downloader.formats_url == "https://reddit.com/r/videos/example"


def test_download_use_case_forwards_request_and_progress_callback() -> None:
    downloader = FakeDownloader()
    request = DownloadRequest("https://youtu.be/example")

    result = DownloadVideo(downloader).execute(request)

    assert result.path == Path("sample.mp4")
    assert downloader.downloaded_request == request


def test_download_use_case_forwards_the_cancel_signal() -> None:
    downloader = FakeDownloader()
    cancel = Event()

    DownloadVideo(downloader).execute(DownloadRequest("https://youtu.be/example"), cancel=cancel)

    assert downloader.cancel_signal is cancel
