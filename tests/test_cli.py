from pathlib import Path

from typer.testing import CliRunner

from dubilant.domain.models import (
    DownloadProgress,
    DownloadRequest,
    DownloadResult,
    MediaFormat,
    MediaInfo,
)
from dubilant.presentation import cli
from dubilant.presentation.bootstrap import Services

runner = CliRunner()


class FakeDownloader:
    def inspect(self, url: str) -> MediaInfo:
        return MediaInfo(
            title="Sample title",
            extractor="YouTube",
            duration_seconds=65,
            uploader="Sample channel",
            formats=(MediaFormat(format_id="18", extension="mp4", resolution="720p"),),
        )

    def list_formats(self, url: str) -> tuple[MediaFormat, ...]:
        return (MediaFormat(format_id="18", extension="mp4", resolution="720p"),)

    def download(self, request: DownloadRequest, progress=None) -> DownloadResult:
        if progress is not None:
            progress(DownloadProgress(percentage=50, downloaded_bytes=512, total_bytes=1024))
            progress(DownloadProgress(percentage=100, downloaded_bytes=1024, total_bytes=1024))
        return DownloadResult(path=request.output_dir / "sample.mp4")


def setup_fake_services(monkeypatch, downloader: FakeDownloader | None = None) -> None:
    from dubilant.application.use_cases import DownloadVideo, InspectMedia, ListFormats

    downloader = downloader or FakeDownloader()
    services = Services(
        inspect_media=InspectMedia(downloader),
        list_formats=ListFormats(downloader),
        download_video=DownloadVideo(downloader),
    )
    monkeypatch.setattr(cli, "build_services", lambda: services)


def test_help_lists_feature_commands() -> None:
    result = runner.invoke(cli.app, ["--help"])

    assert result.exit_code == 0
    assert "inspect" in result.stdout
    assert "formats" in result.stdout
    assert "download" in result.stdout


def test_version_displays_package_version() -> None:
    result = runner.invoke(cli.app, ["--version"])

    assert result.exit_code == 0
    assert result.stdout.strip() == "dubilant 0.1.0"


def test_inspect_displays_normalized_metadata_and_formats(monkeypatch) -> None:
    setup_fake_services(monkeypatch)

    result = runner.invoke(cli.app, ["inspect", "https://youtu.be/example"])

    assert result.exit_code == 0
    assert "Title: Sample title" in result.stdout
    assert "Duration: 1:05" in result.stdout
    assert "18 | mp4 | 720p" in result.stdout


def test_inspect_escapes_terminal_controls_in_external_metadata(monkeypatch) -> None:
    class MetadataInjectionDownloader(FakeDownloader):
        def inspect(self, url: str) -> MediaInfo:
            return MediaInfo(
                title="Title\x1b[2J\nforged",
                extractor="YouTube\u202e",
                duration_seconds=65,
                uploader="Alice\x07",
                availability="public\x1b]52;c;payload",
                formats=(
                    MediaFormat(
                        format_id="18\x1b[31m",
                        extension="mp4\nforged",
                        resolution="720p",
                        video_codec="avc1",
                        audio_codec="mp4a",
                    ),
                ),
            )

    setup_fake_services(monkeypatch, MetadataInjectionDownloader())

    result = runner.invoke(cli.app, ["inspect", "https://youtu.be/example"])

    assert result.exit_code == 0
    assert "\x1b" not in result.stdout
    assert "\x07" not in result.stdout
    assert "\u202e" not in result.stdout
    assert r"\x1b[2J\x0aforged" in result.stdout
    assert r"\x07" in result.stdout
    assert r"\u202e" in result.stdout
    assert r"mp4\x0aforged" in result.stdout


def test_formats_lists_format_details(monkeypatch) -> None:
    setup_fake_services(monkeypatch)

    result = runner.invoke(cli.app, ["formats", "https://reddit.com/r/videos/example"])

    assert result.exit_code == 0
    assert "ID | Extension | Resolution" in result.stdout
    assert "18 | mp4 | 720p" in result.stdout


def test_download_displays_progress_and_output(monkeypatch, tmp_path: Path) -> None:
    setup_fake_services(monkeypatch)

    result = runner.invoke(
        cli.app,
        ["download", "https://youtu.be/example", "--quality", "720p", "--output", str(tmp_path)],
    )

    assert result.exit_code == 0
    assert "50%" in result.stderr
    assert "Downloaded to:" in result.stdout


def test_unsupported_platform_returns_clear_error(monkeypatch) -> None:
    setup_fake_services(monkeypatch)

    result = runner.invoke(cli.app, ["inspect", "https://vimeo.com/example"])

    assert result.exit_code == 1
    assert "Only Reddit and YouTube" in result.stderr


def test_invalid_quality_returns_clear_error(monkeypatch, tmp_path: Path) -> None:
    setup_fake_services(monkeypatch)

    result = runner.invoke(
        cli.app,
        [
            "download",
            "https://youtu.be/example",
            "--quality",
            "720p;best",
            "--output",
            str(tmp_path),
        ],
    )

    assert result.exit_code == 1
    assert "Quality must" in result.stderr
