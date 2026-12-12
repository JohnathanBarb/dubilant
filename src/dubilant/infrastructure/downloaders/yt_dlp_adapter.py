"""yt-dlp adapter implementing the application-owned VideoDownloader port."""

from __future__ import annotations

import re
from collections.abc import Callable
from os import W_OK, access
from pathlib import Path
from typing import NoReturn, Protocol, cast

from yt_dlp import YoutubeDL
from yt_dlp.cookies import SUPPORTED_BROWSERS
from yt_dlp.utils import DownloadError

from dubilant.application.browser_cookies import BrowserAvailability, BrowserCookiesConfig
from dubilant.application.ports import ProgressCallback
from dubilant.domain.errors import (
    AuthenticationRequired,
    DownloadFailed,
    FormatUnavailable,
    InvalidBrowserConfiguration,
    MediaUnavailable,
    MissingDependency,
    OutputAlreadyExists,
    OutputDirectoryError,
    UnsupportedPlatform,
)
from dubilant.domain.models import (
    DownloadProgress,
    DownloadRequest,
    DownloadResult,
    MediaFormat,
    MediaInfo,
)
from dubilant.domain.platforms import validate_media_url
from dubilant.infrastructure.downloaders.yt_dlp_reddit_links import (
    NOT_A_POST,
    RedditShortLinkIE,
)
from dubilant.infrastructure.media.ffmpeg import find_bundled_ffmpeg, find_ffmpeg
from dubilant.infrastructure.system.browser_detection import detect_browser
from dubilant.infrastructure.system.deno import bundled_deno_path

_HTTP_ERROR_PATTERN = re.compile(r"\bHTTP Error\s+(\d{3})\b", re.IGNORECASE)
# The only yt-dlp extractors that may load, matched as whole names, ignoring case. Without
# "generic", a link that leaves Reddit or YouTube has no extractor and is refused.
_ALLOWED_EXTRACTORS = (
    "youtube",
    "youtube:tab",
    "youtube:playlist",
    "youtube:clip",
    "YoutubeYtBe",
    "YoutubeLivestreamEmbed",
    "Reddit",
)
# allowed_extractors only limits the initial registration: yt-dlp still creates an extractor on
# demand when a playlist entry names it, so registration itself is restricted too.
_LOADABLE_EXTRACTORS = frozenset(
    name.lower() for name in (*_ALLOWED_EXTRACTORS, RedditShortLinkIE.IE_NAME)
)


class _YtDlpClient(Protocol):
    """Small typed surface of the engine used by this adapter."""

    def __enter__(self) -> _YtDlpClient: ...

    def __exit__(self, *args: object) -> bool | None: ...

    def extract_info(self, url: str, download: bool = True) -> dict[str, object] | None: ...

    def download(self, url_list: list[str]) -> int: ...

    def prepare_filename(self, info_dict: dict[str, object]) -> str: ...


class _SilentEngineLogger:
    """Discard raw engine messages; only sanitized adapter errors reach the CLI."""

    def debug(self, message: str) -> None:
        del message

    def info(self, message: str) -> None:
        del message

    def warning(self, message: str, once: bool = False) -> None:
        del message, once

    def error(self, message: str) -> None:
        del message


_EngineFactory = Callable[[dict[str, object]], _YtDlpClient]


class _RestrictedYoutubeDL(YoutubeDL):
    """A YoutubeDL that never registers an extractor outside the allowed ones."""

    def add_info_extractor(self, ie):
        if ie.IE_NAME.lower() in _LOADABLE_EXTRACTORS:
            super().add_info_extractor(ie)


def _engine_factory(options: dict[str, object]) -> _YtDlpClient:
    factory = cast(Callable[[dict[str, object]], YoutubeDL], _RestrictedYoutubeDL)
    engine = factory(options)
    engine.add_info_extractor(RedditShortLinkIE())
    return cast(_YtDlpClient, engine)


class YtDlpVideoDownloader:
    """Translate application requests to and from yt-dlp operations."""

    def __init__(
        self,
        engine_factory: _EngineFactory = _engine_factory,
        browser_cookies: BrowserCookiesConfig | None = None,
    ) -> None:
        self._engine_factory = engine_factory
        self._browser_cookies = browser_cookies
        if browser_cookies is not None and browser_cookies.browser not in SUPPORTED_BROWSERS:
            supported = ", ".join(sorted(SUPPORTED_BROWSERS))
            raise InvalidBrowserConfiguration(
                f"Unsupported browser identifier. Supported browsers: {supported}. "
                "Run 'dubilant browsers' to check local detection."
            )

    @staticmethod
    def list_browsers() -> tuple[BrowserAvailability, ...]:
        """List engine-supported browsers with filesystem-only detection hints."""
        browsers: list[BrowserAvailability] = []
        for identifier in sorted(SUPPORTED_BROWSERS):
            application_detected, default_profile_found = detect_browser(identifier)
            browsers.append(
                BrowserAvailability(
                    identifier=identifier,
                    application_detected=application_detected,
                    default_profile_found=default_profile_found,
                )
            )
        return tuple(browsers)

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
            user_progress_hook = self._progress_hook(progress)
        else:
            user_progress_hook = None

        transfer_started = False

        def report_progress(data: dict[str, object]) -> None:
            nonlocal transfer_started
            if data.get("status") in {"downloading", "finished"}:
                transfer_started = True
            if user_progress_hook is not None:
                user_progress_hook(data)

        is_stream_download = False
        try:
            with self._engine_factory(self._base_options(output_dir)) as metadata_engine:
                info = metadata_engine.extract_info(media_url, download=False)
                if info is None:
                    raise MediaUnavailable("No media information was returned for this URL.")

                selector = self._format_selector(request, info)
                output_stem = self._expected_output_stem(metadata_engine, info, output_dir)
                existing_files = self._matching_output_files(output_dir, output_stem)
                if existing_files:
                    raise OutputAlreadyExists(
                        "The output file already exists and was left unchanged: "
                        f"{existing_files[0]}"
                    )

            options["format"] = selector
            options["progress_hooks"] = [report_progress]
            with self._engine_factory(options) as download_engine:
                is_stream_download = True
                return_code = download_engine.download([media_url])
            if return_code != 0:
                raise DownloadFailed(f"The downloader returned a non-zero status ({return_code}).")
        except DownloadError as error:
            self._raise_engine_error(error, downloading=is_stream_download)
        except OSError as error:
            raise OutputDirectoryError(
                f"Could not write to the output directory: {error}"
            ) from error

        output_files = self._matching_output_files(output_dir, output_stem)
        if not transfer_started and output_files:
            raise OutputAlreadyExists(
                f"The output file already exists and was left unchanged: {output_files[0]}"
            )
        if not output_files:
            raise DownloadFailed("The engine completed without creating the expected output file.")
        if request.audio_only:
            output_files = [
                path
                for path in output_files
                if path.suffix.lower() == f".{request.audio_format.lower()}"
            ]
        if len(output_files) != 1:
            raise DownloadFailed("The engine did not produce one unambiguous output file.")
        return DownloadResult(path=output_files[0])

    def _base_options(self, output_dir: Path | None = None) -> dict[str, object]:
        options: dict[str, object] = {
            "quiet": True,
            "no_warnings": True,
            "logger": _SilentEngineLogger(),
            "noplaylist": True,
            "restrictfilenames": True,
            "windowsfilenames": True,
            "nooverwrites": True,
            "ignoreerrors": False,
            "allowed_extractors": list(_ALLOWED_EXTRACTORS),
        }
        bundled_ffmpeg = find_bundled_ffmpeg()
        if bundled_ffmpeg is not None:
            # The directory, so yt-dlp picks up both ffmpeg and ffprobe.
            options["ffmpeg_location"] = str(bundled_ffmpeg.parent)
        bundled_deno = bundled_deno_path()
        if bundled_deno is not None:
            options["js_runtimes"] = {"deno": {"path": str(bundled_deno)}}
        if output_dir is not None:
            options["outtmpl"] = str(output_dir / "%(title)s [%(id)s].%(ext)s")
        if self._browser_cookies is not None:
            options["cookiesfrombrowser"] = (self._browser_cookies.browser, None, None, None)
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
    def _expected_output_stem(
        engine: _YtDlpClient,
        info: dict[str, object],
        output_dir: Path,
    ) -> Path:
        prepared = Path(engine.prepare_filename(info))
        if not prepared.is_absolute():
            prepared = output_dir / prepared
        output_path = prepared.resolve()
        if not output_path.is_relative_to(output_dir):
            raise DownloadFailed("The generated output path is outside the selected directory.")
        return output_path.with_suffix("")

    @staticmethod
    def _matching_output_files(output_dir: Path, output_stem: Path) -> list[Path]:
        prefix = f"{output_stem.name}."
        try:
            return sorted(
                path.resolve()
                for path in output_dir.iterdir()
                if path.is_file() and path.name.casefold().startswith(prefix.casefold())
            )
        except OSError as error:
            raise OutputDirectoryError(
                f"Could not inspect the output directory: {error}"
            ) from error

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
        # First: this engine message quotes the refused URL, which must not be shown.
        if "no suitable extractor" in message:
            raise UnsupportedPlatform(
                "This link does not lead to a supported Reddit or YouTube video. "
                "Links to other sites are not supported."
            ) from None
        if NOT_A_POST.lower() in message:
            raise MediaUnavailable(
                "This Reddit link could not be opened as a post. Open it in a browser and "
                "copy the full address of the post."
            ) from error
        http_error = _HTTP_ERROR_PATTERN.search(str(error))
        if http_error is not None:
            status_code = int(http_error.group(1))
            stage = (
                "during the download operation"
                if downloading
                else "while retrieving media information"
            )
            if status_code == 403:
                detail = (
                    f"The upstream media server returned HTTP 403 Forbidden {stage}. "
                    "The site or CDN may deny this request; dubilant will not retry or bypass it."
                )
            else:
                detail = f"The upstream media server returned HTTP {status_code} {stage}."
            if downloading:
                raise DownloadFailed(detail) from error
            raise MediaUnavailable(detail) from error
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
        if "secretstorage" in message:
            raise MissingDependency(
                "Browser cookie access on Linux requires the optional browser-cookies extra. "
                "Install it with 'uv sync --extra browser-cookies'."
            ) from error
        if not downloading and "[reddit]" in message and "authentication is required" in message:
            raise MediaUnavailable(
                "Could not retrieve media information from Reddit. The page may be publicly "
                "viewable, but Reddit media extraction could not access the media. This does "
                "not confirm that account authentication is required."
            ) from error
        if any(
            phrase in message
            for phrase in (
                "sign in",
                "log in",
                "authentication required",
                "login required",
            )
        ):
            raise AuthenticationRequired(
                "Authentication is required for this media. Browser cookies are opt-in; use "
                "'--cookies-from-browser BROWSER' only for media you are authorized to access."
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
