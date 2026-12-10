"""yt-dlp adapter implementing the application-owned VideoDownloader port."""

from __future__ import annotations

from collections.abc import Callable
from os import W_OK, access
from pathlib import Path
from typing import NoReturn, Protocol, cast

from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError

from dubilant.application.ports import ProgressCallback
from dubilant.domain.errors import (
    AuthenticationRequired,
    DownloadFailed,
    FormatUnavailable,
    MediaUnavailable,
    MissingDependency,
    OutputAlreadyExists,
    OutputDirectoryError,
)
from dubilant.domain.models import (
    DownloadProgress,
    DownloadRequest,
    DownloadResult,
    MediaFormat,
    MediaInfo,
)
from dubilant.domain.platforms import validate_media_url
from dubilant.infrastructure.media.ffmpeg import find_ffmpeg


class _YtDlpClient(Protocol):
    """Small typed surface of the engine used by this adapter."""

    params: dict[str, object]
    format_selector: object

    def __enter__(self) -> _YtDlpClient: ...

    def __exit__(self, *args: object) -> bool | None: ...

    def extract_info(self, url: str, download: bool = True) -> dict[str, object] | None: ...

    def process_ie_result(
        self,
        ie_result: dict[str, object],
        download: bool = True,
        extra_info: dict[str, object] | None = None,
    ) -> dict[str, object] | None: ...

    def prepare_filename(self, info_dict: dict[str, object]) -> str: ...

    def build_format_selector(self, format_spec: str) -> object: ...


_EngineFactory = Callable[[dict[str, object]], _YtDlpClient]


def _engine_factory(options: dict[str, object]) -> _YtDlpClient:
    factory = cast(Callable[[dict[str, object]], _YtDlpClient], YoutubeDL)
    return factory(options)


class YtDlpVideoDownloader:
    """Translate application requests to and from yt-dlp operations."""

    def __init__(self, engine_factory: _EngineFactory = _engine_factory) -> None:
        self._engine_factory = engine_factory

    def inspect(self, url: str) -> MediaInfo:
        media_url = validate_media_url(url)
        try:
            with self._engine_factory(self._base_options()) as engine:
                info = engine.extract_info(media_url, download=False)
        except DownloadError as error:
            self._raise_engine_error(error)
        if info is None:
            raise MediaUnavailable("No media information was returned for this URL.")
        return self._to_media_info(info)

    def list_formats(self, url: str) -> tuple[MediaFormat, ...]:
        return self.inspect(url).formats

    def download(
        self,
        request: DownloadRequest,
        progress: ProgressCallback | None = None,
    ) -> DownloadResult:
        media_url = validate_media_url(request.url)
        output_dir = self._prepare_output_directory(request.output_dir)
        if request.audio_only and find_ffmpeg() is None:
            raise MissingDependency(
                "FFmpeg is required for audio-only output. Install FFmpeg and try again."
            )

        options = self._base_options(output_dir)
        if request.audio_only:
            options["postprocessors"] = [
                {
                    "key": "FFmpegExtractAudio",
                    "preferredcodec": request.audio_format,
                }
            ]
        if progress is not None:
            options["progress_hooks"] = [self._progress_hook(progress)]

        try:
            with self._engine_factory(options) as engine:
                info = engine.extract_info(media_url, download=False)
                if info is None:
                    raise MediaUnavailable("No media information was returned for this URL.")

                selector = self._format_selector(request, info)
                engine.params["format"] = selector
                engine.format_selector = engine.build_format_selector(selector)
                selected_info = engine.process_ie_result(info, download=False)
                if selected_info is None:
                    raise MediaUnavailable("No media information was returned for this URL.")
                output_path = self._expected_output_path(engine, selected_info, output_dir, request)
                if output_path.exists():
                    raise OutputAlreadyExists(
                        f"The output file already exists and was left unchanged: {output_path}"
                    )

                engine.process_ie_result(selected_info, download=True)
        except DownloadError as error:
            self._raise_engine_error(error, downloading=True)
        except OSError as error:
            raise OutputDirectoryError(
                f"Could not write to the output directory: {error}"
            ) from error

        if not output_path.is_file():
            raise DownloadFailed("The engine completed without creating the expected output file.")
        return DownloadResult(path=output_path)

    @staticmethod
    def _base_options(output_dir: Path | None = None) -> dict[str, object]:
        options: dict[str, object] = {
            "quiet": True,
            "no_warnings": True,
            "noplaylist": True,
            "restrictfilenames": True,
            "windowsfilenames": True,
            "nooverwrites": True,
            "ignoreerrors": False,
        }
        if output_dir is not None:
            options["outtmpl"] = str(output_dir / "%(title)s [%(id)s].%(ext)s")
        return options

    @staticmethod
    def _prepare_output_directory(path: Path) -> Path:
        try:
            output_dir = path.expanduser().resolve()
            output_dir.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            raise OutputDirectoryError(
                f"Could not prepare the output directory: {error}"
            ) from error
        if not output_dir.is_dir() or not output_dir.exists():
            raise OutputDirectoryError("The output path is not a directory.")
        if not access(output_dir, W_OK):
            raise OutputDirectoryError("The output directory is not writable.")
        return output_dir

    @staticmethod
    def _expected_output_path(
        engine: _YtDlpClient,
        info: dict[str, object],
        output_dir: Path,
        request: DownloadRequest,
    ) -> Path:
        prepared = Path(engine.prepare_filename(info))
        if not prepared.is_absolute():
            prepared = output_dir / prepared
        output_path = prepared.resolve()
        if not output_path.is_relative_to(output_dir):
            raise DownloadFailed("The generated output path is outside the selected directory.")
        if request.audio_only:
            output_path = output_path.with_suffix(f".{request.audio_format.lower()}")
        return output_path

    @staticmethod
    def _format_selector(request: DownloadRequest, info: dict[str, object]) -> str:
        if request.audio_only:
            return "bestaudio/best"

        formats = info.get("formats")
        format_entries = (
            [entry for entry in formats if isinstance(entry, dict)]
            if isinstance(formats, list)
            else []
        )

        def has_video(entry: dict[object, object]) -> bool:
            return entry.get("vcodec") not in (None, "none")

        def has_audio(entry: dict[object, object]) -> bool:
            return entry.get("acodec") not in (None, "none")

        ffmpeg_available = find_ffmpeg() is not None
        if request.quality == "best":
            if ffmpeg_available:
                return "bestvideo*+bestaudio/best"
            combined_formats = [
                entry for entry in format_entries if has_video(entry) and has_audio(entry)
            ]
            split_video_formats = [
                entry for entry in format_entries if has_video(entry) and not has_audio(entry)
            ]
            split_audio_exists = any(
                has_audio(entry) and not has_video(entry) for entry in format_entries
            )
            if combined_formats:
                best_combined = max(_format_score(entry) for entry in combined_formats)
                best_split_video = max(
                    (_format_score(entry) for entry in split_video_formats),
                    default=(-1.0, -1.0),
                )
                if not split_audio_exists or best_split_video <= best_combined:
                    return "best"
            raise MissingDependency(
                "FFmpeg is required to combine the best video and audio streams. Install FFmpeg."
            )

        height = int(request.quality.removesuffix("p"))
        matching_video = [
            entry for entry in format_entries if has_video(entry) and entry.get("height") == height
        ]
        if not matching_video:
            raise FormatUnavailable(f"The requested resolution {request.quality} is not available.")
        if ffmpeg_available:
            return f"bestvideo[height={height}]+bestaudio/best[height={height}]"
        if any(has_audio(entry) for entry in matching_video):
            return f"best[height={height}]"
        raise MissingDependency(
            "FFmpeg is required to combine the requested video resolution with audio. "
            "Install FFmpeg."
        )

    @staticmethod
    def _progress_hook(callback: ProgressCallback) -> Callable[[dict[str, object]], None]:
        def report(data: dict[str, object]) -> None:
            status = data.get("status")
            if status not in {"downloading", "finished"}:
                return

            downloaded = _as_int(data.get("downloaded_bytes"))
            total = _as_int(data.get("total_bytes")) or _as_int(data.get("total_bytes_estimate"))
            percentage: float | None = None
            if downloaded is not None and total is not None and total > 0:
                percentage = min(100.0, downloaded * 100.0 / total)

            callback(
                DownloadProgress(
                    percentage=percentage,
                    downloaded_bytes=downloaded,
                    total_bytes=total,
                    speed_bytes_per_second=_as_float(data.get("speed")),
                    eta_seconds=_as_int(data.get("eta")),
                )
            )

        return report

    @staticmethod
    def _to_media_info(info: dict[str, object]) -> MediaInfo:
        raw_formats = info.get("formats")
        formats = (
            tuple(_to_media_format(entry) for entry in raw_formats if isinstance(entry, dict))
            if isinstance(raw_formats, list)
            else ()
        )

        duration_value = info.get("duration")
        duration = (
            float(duration_value)
            if isinstance(duration_value, (int, float)) and duration_value >= 0
            else None
        )
        availability = _as_string(info.get("availability"))
        if availability is None and info.get("is_live") is True:
            availability = "live"

        return MediaInfo(
            title=_as_string(info.get("title")) or "Untitled media",
            extractor=_as_string(info.get("extractor_key"))
            or _as_string(info.get("extractor"))
            or "unknown",
            duration_seconds=duration,
            uploader=_as_string(info.get("uploader")) or _as_string(info.get("channel")),
            formats=formats,
            availability=availability,
        )

    @staticmethod
    def _raise_engine_error(error: DownloadError, downloading: bool = False) -> NoReturn:
        message = str(error).lower()
        if any(
            phrase in message
            for phrase in ("no space left on device", "disk quota exceeded", "errno 28")
        ):
            raise OutputDirectoryError(
                "The output disk is full or has reached its storage quota."
            ) from error
        if "permission denied" in message or "errno 13" in message:
            raise OutputDirectoryError(
                "Permission was denied while writing the output file."
            ) from error
        if any(
            phrase in message
            for phrase in ("requested format is not available", "requested format not available")
        ):
            raise FormatUnavailable(
                "The requested format is not available for this media."
            ) from error
        if "ffmpeg" in message and any(
            phrase in message for phrase in ("not found", "not installed")
        ):
            raise MissingDependency(
                "FFmpeg is required for this operation. Install FFmpeg and try again."
            ) from error
        if any(
            phrase in message
            for phrase in ("sign in", "log in", "authentication required", "login required")
        ):
            raise AuthenticationRequired(
                "This media requires authentication. dubilant does not handle credentials "
                "or bypass access restrictions."
            ) from error
        if downloading:
            raise DownloadFailed(
                "The media download failed. Check the connection and that the public media "
                "is available."
            ) from error
        raise MediaUnavailable(
            "Could not retrieve media information. Check the connection and that the public "
            "media is available."
        ) from error


def _as_string(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _as_int(value: object) -> int | None:
    return int(value) if isinstance(value, (int, float)) and value >= 0 else None


def _as_float(value: object) -> float | None:
    return float(value) if isinstance(value, (int, float)) and value >= 0 else None


def _format_score(entry: dict[object, object]) -> tuple[float, float]:
    height = _as_float(entry.get("height")) or 0.0
    bitrate = _as_float(entry.get("tbr")) or 0.0
    return height, bitrate


def _to_media_format(entry: dict[object, object]) -> MediaFormat:
    format_id = _as_string(entry.get("format_id")) or "unknown"
    ext = _as_string(entry.get("ext"))
    height = _as_int(entry.get("height"))
    width = _as_int(entry.get("width"))
    resolution = _as_string(entry.get("resolution"))
    if resolution is None and height is not None:
        resolution = f"{width}x{height}" if width is not None else f"{height}p"

    video_codec = _as_string(entry.get("vcodec"))
    audio_codec = _as_string(entry.get("acodec"))
    filesize = _as_int(entry.get("filesize")) or _as_int(entry.get("filesize_approx"))
    return MediaFormat(
        format_id=format_id,
        extension=ext,
        resolution=resolution,
        video_codec=None if video_codec == "none" else video_codec,
        audio_codec=None if audio_codec == "none" else audio_codec,
        filesize_bytes=filesize,
    )
