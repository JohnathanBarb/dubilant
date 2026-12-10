"""Use cases for inspecting and downloading supported media."""

from dubilant.application.ports import ProgressCallback, VideoDownloader
from dubilant.domain.models import DownloadRequest, DownloadResult, MediaFormat, MediaInfo
from dubilant.domain.platforms import validate_media_url


class InspectMedia:
    """Retrieve metadata for one supported media URL."""

    def __init__(self, downloader: VideoDownloader) -> None:
        self._downloader = downloader

    def execute(self, url: str) -> MediaInfo:
        return self._downloader.inspect(validate_media_url(url))


class ListFormats:
    """Retrieve the formats available for one supported media URL."""

    def __init__(self, downloader: VideoDownloader) -> None:
        self._downloader = downloader

    def execute(self, url: str) -> tuple[MediaFormat, ...]:
        return self._downloader.list_formats(validate_media_url(url))


class DownloadVideo:
    """Execute one validated download request."""

    def __init__(self, downloader: VideoDownloader) -> None:
        self._downloader = downloader

    def execute(
        self,
        request: DownloadRequest,
        progress: ProgressCallback | None = None,
    ) -> DownloadResult:
        return self._downloader.download(request, progress)
