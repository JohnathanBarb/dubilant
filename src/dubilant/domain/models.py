"""Application-owned media and download data types."""

import re
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from dubilant.domain.errors import InvalidDownloadOptions
from dubilant.domain.platforms import validate_media_url

# The accepted video qualities, shared by validation and by the window's list.
QUALITY_CHOICES: tuple[str, ...] = (
    "best",
    "144p",
    "240p",
    "360p",
    "480p",
    "720p",
    "1080p",
    "1440p",
    "2160p",
    "4320p",
)
_QUALITY_PATTERN = re.compile("|".join(re.escape(choice) for choice in QUALITY_CHOICES))
_AUDIO_EXTENSION_PATTERN = re.compile(r"^[a-zA-Z0-9]{1,10}$")


class DownloadStatus(StrEnum):
    """Terminal state for an individual download operation."""

    COMPLETED = "completed"


class MediaFormat(BaseModel):
    """Normalized description of one available media format."""

    model_config = ConfigDict(frozen=True)

    format_id: str
    extension: str | None = None
    resolution: str | None = None
    video_codec: str | None = None
    audio_codec: str | None = None
    filesize_bytes: int | None = Field(default=None, ge=0)


class MediaInfo(BaseModel):
    """Normalized metadata for a media URL."""

    model_config = ConfigDict(frozen=True)

    title: str
    extractor: str
    duration_seconds: float | None = Field(default=None, ge=0)
    uploader: str | None = None
    formats: tuple[MediaFormat, ...] = ()
    availability: str | None = None


class DownloadResult(BaseModel):
    """Normalized result of a completed download."""

    model_config = ConfigDict(frozen=True)

    path: Path
    status: DownloadStatus = DownloadStatus.COMPLETED


@dataclass(frozen=True, slots=True)
class DownloadRequest:
    """Validated options for one download."""

    url: str
    output_dir: Path = field(default_factory=Path.cwd)
    quality: str = "best"
    audio_only: bool = False
    audio_format: str = "mp3"

    def __post_init__(self) -> None:
        validate_media_url(self.url)
        if _QUALITY_PATTERN.fullmatch(self.quality) is None:
            raise InvalidDownloadOptions(
                f"Quality must be 'best' or one of {', '.join(QUALITY_CHOICES[1:])}."
            )
        if _AUDIO_EXTENSION_PATTERN.fullmatch(self.audio_format) is None:
            raise InvalidDownloadOptions(
                "Audio format must be a file extension containing letters or numbers."
            )


@dataclass(frozen=True, slots=True)
class DownloadProgress:
    """Engine-independent download progress information."""

    percentage: float | None = None
    downloaded_bytes: int | None = None
    total_bytes: int | None = None
    speed_bytes_per_second: float | None = None
    eta_seconds: int | None = None
