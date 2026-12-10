"""Application-owned contracts for media download infrastructure."""

from collections.abc import Callable
from typing import Protocol

from dubilant.domain.models import (
    DownloadProgress,
    DownloadRequest,
    DownloadResult,
    MediaFormat,
    MediaInfo,
)

ProgressCallback = Callable[[DownloadProgress], None]


class VideoDownloader(Protocol):
    """Operations required by the application's media use cases."""

    def inspect(self, url: str) -> MediaInfo:
        """Retrieve normalized media metadata without downloading media."""

    def list_formats(self, url: str) -> tuple[MediaFormat, ...]:
        """List normalized formats without downloading media."""

    def download(
        self,
        request: DownloadRequest,
        progress: ProgressCallback | None = None,
    ) -> DownloadResult:
        """Download media and report normalized progress updates."""
