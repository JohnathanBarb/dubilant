from __future__ import annotations

from pathlib import Path
from typing import cast

import pytest
from yt_dlp.utils import DownloadError

from dubilant.application.browser_cookies import BrowserCookiesConfig
from dubilant.domain.errors import (
    AuthenticationRequired,
    DownloadFailed,
    FormatUnavailable,
    InvalidBrowserConfiguration,
    MediaUnavailable,
    MissingDependency,
    OutputAlreadyExists,
    OutputDirectoryError,
)
from dubilant.domain.models import DownloadProgress, DownloadRequest
from dubilant.infrastructure.downloaders import yt_dlp_adapter
from dubilant.infrastructure.downloaders.yt_dlp_adapter import YtDlpVideoDownloader


class FakeEngine:
    def __init__(self, options: dict[str, object], output_path: Path) -> None:
        self.params = options
        self.format_selector: object = options.get("format", "best")
        self.output_path = output_path
        self.extract_info_calls: list[tuple[str, bool]] = []
        self.download_urls: list[str] = []
        self.download_error: DownloadError | None = None
        self.process_calls: list[bool] = []
        self.info: dict[str, object] = {
            "title": "A sample video",
            "id": "abc123",
            "extractor_key": "YouTube",
            "duration": 90,
            "uploader": "Example channel",
            "availability": "public",
            "formats": [
                {
                    "format_id": "18",
                    "ext": "mp4",
                    "height": 720,
                    "width": 1280,
                    "vcodec": "avc1",
                    "acodec": "mp4a",
                    "filesize_approx": 1024,
                },
                {
                    "format_id": "22",
                    "ext": "mp4",
                    "height": 720,
                    "width": 1280,
                    "vcodec": "avc1",
                    "acodec": "mp4a",
                    "filesize": 2048,
                },
            ],
        }
        self.process_called = False

    def __enter__(self) -> FakeEngine:
        return self

    def __exit__(self, *args: object) -> bool:
        return False

    def extract_info(self, url: str, download: bool = True) -> dict[str, object] | None:
        self.extract_info_calls.append((url, download))
        return self.info

    def process_ie_result(
        self,
        ie_result: dict[str, object],
        download: bool = True,
        extra_info: dict[str, object] | None = None,
    ) -> dict[str, object] | None:
        self.process_calls.append(download)
        if download:
            raise DownloadError("HTTP Error 403: Forbidden (expired extracted stream URL)")
        return ie_result

    def download(self, url_list: list[str]) -> int:
        self.download_urls = url_list
        if self.download_error is not None:
            raise self.download_error
        self._emit_progress()
        output_path = self.output_path
        postprocessors = self.params.get("postprocessors")
        if isinstance(postprocessors, list) and postprocessors:
            postprocessor = postprocessors[0]
            if isinstance(postprocessor, dict):
                audio_format = postprocessor.get("preferredcodec")
                if isinstance(audio_format, str):
                    output_path = output_path.with_suffix(f".{audio_format}")
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"media")
        return 0

    def _emit_progress(self) -> None:
        hooks = self.params.get("progress_hooks")
        if not isinstance(hooks, list):
            return
        for hook in hooks:
            if callable(hook):
                hook({"status": "downloading", "downloaded_bytes": 1, "total_bytes": 1})

    def prepare_filename(self, info_dict: dict[str, object]) -> str:
        return str(self.output_path)

    def build_format_selector(self, format_spec: str) -> object:
        return format_spec


def make_factory(
    path: Path,
    captured: list[FakeEngine],
    download_error: DownloadError | None = None,
):
    def factory(options: dict[str, object]) -> FakeEngine:
        engine = FakeEngine(options, path)
        if "format" in options:
            engine.download_error = download_error
        captured.append(engine)
        return engine

    return factory


def test_inspect_normalizes_engine_metadata_and_formats(tmp_path: Path) -> None:
    engines: list[FakeEngine] = []
    downloader = YtDlpVideoDownloader(make_factory(tmp_path / "sample.mp4", engines))

    media = downloader.inspect("https://youtu.be/example")

    assert media.title == "A sample video"
    assert media.extractor == "YouTube"
    assert media.duration_seconds == 90
    assert media.uploader == "Example channel"
    assert media.formats[0].resolution == "1280x720"
    assert media.formats[0].filesize_bytes == 1024
    assert engines[0].params["noplaylist"] is True
    assert engines[0].process_called is False


def test_inspect_omits_browser_cookie_option_by_default(tmp_path: Path) -> None:
    engines: list[FakeEngine] = []
    downloader = YtDlpVideoDownloader(make_factory(tmp_path / "sample.mp4", engines))

    downloader.inspect("https://youtu.be/example")

    assert "cookiesfrombrowser" not in engines[0].params


def test_engine_options_use_silent_logger(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    engines: list[FakeEngine] = []
    downloader = YtDlpVideoDownloader(make_factory(tmp_path / "sample.mp4", engines))
    secret = "private-cookie-value"

    downloader.inspect("https://youtu.be/example")
    logger = engines[0].params["logger"]
    assert isinstance(logger, yt_dlp_adapter._SilentEngineLogger)
    logger.error(secret)

    assert secret not in caplog.text


def test_inspect_passes_browser_cookie_option_to_engine(tmp_path: Path) -> None:
    engines: list[FakeEngine] = []
    downloader = YtDlpVideoDownloader(
        make_factory(tmp_path / "sample.mp4", engines),
        BrowserCookiesConfig(browser="Brave"),
    )

    downloader.inspect("https://youtu.be/example")

    assert engines[0].params["cookiesfrombrowser"] == ("brave", None, None, None)


def test_download_passes_browser_cookie_option_to_metadata_and_download_engines(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(yt_dlp_adapter, "find_ffmpeg", lambda: Path("/usr/bin/ffmpeg"))
    engines: list[FakeEngine] = []
    downloader = YtDlpVideoDownloader(
        make_factory(tmp_path / "out" / "sample.mp4", engines),
        BrowserCookiesConfig(browser="brave"),
    )

    downloader.download(DownloadRequest("https://youtu.be/example", output_dir=tmp_path / "out"))

    assert len(engines) == 2
    assert all(
        engine.params["cookiesfrombrowser"] == ("brave", None, None, None) for engine in engines
    )


@pytest.mark.parametrize("audio_only", [False, True])
def test_download_points_engine_at_bundled_ffmpeg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, audio_only: bool
) -> None:
    bundled = tmp_path / "bundle" / "ffmpeg" / "bin" / "ffmpeg"
    monkeypatch.setattr(yt_dlp_adapter, "find_ffmpeg", lambda: bundled)
    monkeypatch.setattr(yt_dlp_adapter, "find_bundled_ffmpeg", lambda: bundled)
    engines: list[FakeEngine] = []
    downloader = YtDlpVideoDownloader(make_factory(tmp_path / "out" / "sample.mp4", engines))

    downloader.download(
        DownloadRequest(
            "https://youtu.be/example", output_dir=tmp_path / "out", audio_only=audio_only
        )
    )

    assert all(engine.params["ffmpeg_location"] == str(bundled.parent) for engine in engines)


def test_download_leaves_ffmpeg_lookup_to_the_engine_without_a_bundle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(yt_dlp_adapter, "find_ffmpeg", lambda: Path("/usr/bin/ffmpeg"))
    monkeypatch.setattr(yt_dlp_adapter, "find_bundled_ffmpeg", lambda: None)
    engines: list[FakeEngine] = []
    downloader = YtDlpVideoDownloader(make_factory(tmp_path / "out" / "sample.mp4", engines))

    downloader.download(DownloadRequest("https://youtu.be/example", output_dir=tmp_path / "out"))

    assert all("ffmpeg_location" not in engine.params for engine in engines)


def test_unsupported_browser_config_has_safe_error() -> None:
    config = BrowserCookiesConfig(browser="not-a-real-browser")

    with pytest.raises(InvalidBrowserConfiguration, match="Supported browsers") as error:
        YtDlpVideoDownloader(browser_cookies=config)

    assert "not-a-real-browser" not in str(error.value)


def test_browser_list_uses_engine_support_and_system_detection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(yt_dlp_adapter, "SUPPORTED_BROWSERS", {"safari", "brave"})
    detected: list[str] = []

    def fake_detect(browser: str) -> tuple[bool | None, bool | None]:
        detected.append(browser)
        return browser == "brave", browser == "brave"

    monkeypatch.setattr(yt_dlp_adapter, "detect_browser", fake_detect)

    browsers = YtDlpVideoDownloader.list_browsers()

    assert [browser.identifier for browser in browsers] == ["brave", "safari"]
    assert all(browser.supported_by_yt_dlp for browser in browsers)
    assert [browser.application_detected for browser in browsers] == [True, False]
    assert detected == ["brave", "safari"]


def test_download_uses_no_overwrite_and_returns_created_file(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(yt_dlp_adapter, "find_ffmpeg", lambda: Path("/usr/bin/ffmpeg"))
    output_path = tmp_path / "out" / "sample.mp4"
    engines: list[FakeEngine] = []
    downloader = YtDlpVideoDownloader(make_factory(output_path, engines))
    request = DownloadRequest(
        "https://youtu.be/example", output_dir=tmp_path / "out", quality="720p"
    )

    result = downloader.download(request)

    assert result.path == output_path.resolve()
    assert result.path.read_bytes() == b"media"
    assert engines[0].extract_info_calls == [("https://youtu.be/example", False)]
    assert all("cookiesfrombrowser" not in engine.params for engine in engines)
    assert engines[1].params["nooverwrites"] is True
    assert engines[1].params["format"] == "bestvideo[height=720]+bestaudio/best[height=720]"
    assert engines[1].download_urls == ["https://youtu.be/example"]
    assert engines[0].process_calls == []
    assert engines[1].process_calls == []


def test_download_uses_public_download_api_instead_of_reusing_extracted_result(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(yt_dlp_adapter, "find_ffmpeg", lambda: Path("/usr/bin/ffmpeg"))
    output_path = tmp_path / "out" / "sample.mp4"
    engines: list[FakeEngine] = []
    downloader = YtDlpVideoDownloader(make_factory(output_path, engines))

    result = downloader.download(
        DownloadRequest("https://youtu.be/example", output_dir=tmp_path / "out", quality="720p")
    )

    assert result.path == output_path.resolve()
    assert engines[0].extract_info_calls == [("https://youtu.be/example", False)]
    assert engines[1].download_urls == ["https://youtu.be/example"]
    assert engines[0].process_calls == []
    assert engines[1].process_calls == []


def test_download_refuses_existing_output_without_touching_it(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(yt_dlp_adapter, "find_ffmpeg", lambda: Path("/usr/bin/ffmpeg"))
    output_path = tmp_path / "out" / "sample.mp4"
    output_path.parent.mkdir()
    output_path.write_bytes(b"keep")
    engines: list[FakeEngine] = []
    downloader = YtDlpVideoDownloader(make_factory(output_path, engines))

    with pytest.raises(OutputAlreadyExists):
        downloader.download(
            DownloadRequest("https://youtu.be/example", output_dir=tmp_path / "out")
        )

    assert output_path.read_bytes() == b"keep"
    assert len(engines) == 1
    assert engines[0].download_urls == []


def test_quality_must_be_available_exactly(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(yt_dlp_adapter, "find_ffmpeg", lambda: None)
    downloader = YtDlpVideoDownloader(make_factory(tmp_path / "sample.mp4", []))

    with pytest.raises(FormatUnavailable, match="1080p"):
        downloader.download(
            DownloadRequest("https://youtu.be/example", output_dir=tmp_path, quality="1080p")
        )


def test_split_best_streams_require_ffmpeg(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(yt_dlp_adapter, "find_ffmpeg", lambda: None)
    engine = FakeEngine({}, tmp_path / "sample.mp4")
    engine.info["formats"] = [
        {"format_id": "video", "height": 1080, "vcodec": "avc1", "acodec": "none"},
        {"format_id": "audio", "vcodec": "none", "acodec": "mp4a"},
    ]
    downloader = YtDlpVideoDownloader(lambda options: engine)

    with pytest.raises(MissingDependency, match="FFmpeg"):
        downloader.download(DownloadRequest("https://youtu.be/example", output_dir=tmp_path))


def test_best_requires_ffmpeg_when_split_streams_offer_higher_resolution(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(yt_dlp_adapter, "find_ffmpeg", lambda: None)
    engine = FakeEngine({}, tmp_path / "sample.mp4")
    engine.info["formats"] = [
        {"format_id": "combined", "height": 720, "vcodec": "avc1", "acodec": "mp4a"},
        {"format_id": "video", "height": 1080, "vcodec": "avc1", "acodec": "none"},
        {"format_id": "audio", "vcodec": "none", "acodec": "mp4a"},
    ]
    downloader = YtDlpVideoDownloader(lambda options: engine)

    with pytest.raises(MissingDependency, match="best video and audio"):
        downloader.download(DownloadRequest("https://youtu.be/example", output_dir=tmp_path))


def test_audio_only_converts_to_requested_format(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(yt_dlp_adapter, "find_ffmpeg", lambda: Path("/usr/bin/ffmpeg"))
    output_path = tmp_path / "out" / "sample.webm"
    engines: list[FakeEngine] = []
    downloader = YtDlpVideoDownloader(make_factory(output_path, engines))

    result = downloader.download(
        DownloadRequest(
            "https://youtu.be/example",
            output_dir=tmp_path / "out",
            audio_only=True,
            audio_format="mp3",
        )
    )

    assert result.path == output_path.with_suffix(".mp3")
    assert result.path.is_file()
    assert engines[1].params["postprocessors"] == [
        {"key": "FFmpegExtractAudio", "preferredcodec": "mp3"}
    ]


def test_audio_only_requires_ffmpeg(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(yt_dlp_adapter, "find_ffmpeg", lambda: None)
    downloader = YtDlpVideoDownloader(make_factory(tmp_path / "sample.mp4", []))

    with pytest.raises(MissingDependency, match="audio-only"):
        downloader.download(
            DownloadRequest("https://youtu.be/example", output_dir=tmp_path, audio_only=True)
        )


def test_download_rejects_nonwritable_output_directory(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(yt_dlp_adapter, "access", lambda path, mode: False)
    downloader = YtDlpVideoDownloader(make_factory(tmp_path / "sample.mp4", []))

    with pytest.raises(OutputDirectoryError, match="not writable"):
        downloader.download(DownloadRequest("https://youtu.be/example", output_dir=tmp_path))


def test_progress_hook_normalizes_engine_values() -> None:
    updates: list[DownloadProgress] = []
    hook = YtDlpVideoDownloader._progress_hook(updates.append)

    hook(
        {
            "status": "downloading",
            "downloaded_bytes": 50,
            "total_bytes": 100,
            "speed": 25.0,
            "eta": 2,
        }
    )

    assert updates == [
        DownloadProgress(
            percentage=50.0,
            downloaded_bytes=50,
            total_bytes=100,
            speed_bytes_per_second=25.0,
            eta_seconds=2,
        )
    ]


def test_authentication_error_is_translated_without_engine_text() -> None:
    with pytest.raises(AuthenticationRequired, match="cookies are opt-in"):
        YtDlpVideoDownloader._raise_engine_error(
            cast(DownloadError, DownloadError("Please sign in"))
        )


def test_secretstorage_error_is_sanitized() -> None:
    secret = "browser-cookie-secret-value"

    with pytest.raises(MissingDependency) as error:
        YtDlpVideoDownloader._raise_engine_error(
            cast(
                DownloadError,
                DownloadError(f"secretstorage not available; offending value: {secret}"),
            )
        )

    assert "browser-cookies" in str(error.value)
    assert secret not in str(error.value)


def test_authentication_error_is_sanitized_from_engine_text(
    caplog: pytest.LogCaptureFixture,
) -> None:
    secret = "browser-cookie-secret-value"

    with pytest.raises(AuthenticationRequired) as error:
        YtDlpVideoDownloader._raise_engine_error(
            cast(DownloadError, DownloadError(f"Please sign in with {secret}"))
        )

    assert "--cookies-from-browser BROWSER" in str(error.value)
    assert secret not in str(error.value)
    assert secret not in caplog.text


def test_reddit_inspect_error_does_not_claim_authentication_is_required() -> None:
    engine_message = (
        "[Reddit] 1yh7p7v: Account authentication is required. "
        "Use --cookies-from-browser or --cookies for the authentication."
    )

    with pytest.raises(MediaUnavailable) as error:
        YtDlpVideoDownloader._raise_engine_error(cast(DownloadError, DownloadError(engine_message)))

    assert "may be publicly viewable" in str(error.value)
    assert "media extraction could not access" in str(error.value)
    assert "does not confirm that account authentication is required" in str(error.value)
    assert "cookies" not in str(error.value).lower()
    assert "--cookies" not in str(error.value)
    assert "1yh7p7v" not in str(error.value)


def test_other_extractor_authentication_message_uses_generic_inspect_error() -> None:
    engine_message = "[Vimeo] Account authentication is required."

    with pytest.raises(MediaUnavailable) as error:
        YtDlpVideoDownloader._raise_engine_error(cast(DownloadError, DownloadError(engine_message)))

    assert str(error.value) == (
        "Could not retrieve media information. Check the connection and that the public media "
        "is available."
    )
    assert "Reddit" not in str(error.value)
    assert "authentication is required" not in str(error.value)


def test_reddit_download_authentication_message_uses_generic_download_error() -> None:
    engine_message = "[Reddit] 1yh7p7v: Account authentication is required."

    with pytest.raises(DownloadFailed) as error:
        YtDlpVideoDownloader._raise_engine_error(
            cast(DownloadError, DownloadError(engine_message)), downloading=True
        )

    assert str(error.value) == (
        "The media download failed. Check the connection and that the public media is available."
    )
    assert "Reddit" not in str(error.value)
    assert "media information" not in str(error.value)
    assert "authentication is required" not in str(error.value)


def test_download_http_403_before_transfer_is_reported_without_raw_url(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(yt_dlp_adapter, "find_ffmpeg", lambda: Path("/usr/bin/ffmpeg"))
    signed_url = "https://cdn.example/video?token=private-value"
    engines: list[FakeEngine] = []
    downloader = YtDlpVideoDownloader(
        make_factory(
            tmp_path / "sample.mp4",
            engines,
            DownloadError(f"HTTP Error 403: Forbidden for {signed_url}"),
        )
    )
    progress_updates: list[DownloadProgress] = []

    with pytest.raises(DownloadFailed) as error:
        downloader.download(
            DownloadRequest("https://youtu.be/example", output_dir=tmp_path),
            progress_updates.append,
        )

    message = str(error.value)
    assert "HTTP 403 Forbidden" in message
    assert "upstream media server" in message
    assert "during the download operation" in message
    assert "serving the media stream" not in message
    assert "will not retry or bypass" in message
    assert "private-value" not in message
    assert progress_updates == []
    assert len(engines) == 2
    assert engines[1].download_urls == ["https://youtu.be/example"]


def test_other_stream_http_status_is_distinguished_from_403(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(yt_dlp_adapter, "find_ffmpeg", lambda: Path("/usr/bin/ffmpeg"))
    engines: list[FakeEngine] = []
    downloader = YtDlpVideoDownloader(
        make_factory(
            tmp_path / "sample.mp4", engines, DownloadError("HTTP Error 500: Server Error")
        )
    )

    with pytest.raises(DownloadFailed, match="HTTP 500") as error:
        downloader.download(DownloadRequest("https://youtu.be/example", output_dir=tmp_path))

    assert "HTTP 403" not in str(error.value)


def test_disk_full_error_is_reported_as_output_failure() -> None:
    with pytest.raises(OutputDirectoryError, match="disk is full"):
        YtDlpVideoDownloader._raise_engine_error(
            cast(DownloadError, DownloadError("[Errno 28] No space left on device")),
            downloading=True,
        )


def test_engine_output_path_cannot_escape_selected_directory(tmp_path: Path) -> None:
    engine = FakeEngine({}, tmp_path / "outside.mp4")

    with pytest.raises(DownloadFailed, match="outside the selected directory"):
        YtDlpVideoDownloader._expected_output_stem(
            engine,
            engine.info,
            tmp_path / "inside",
        )
