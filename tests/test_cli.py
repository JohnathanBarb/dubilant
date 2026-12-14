import subprocess
import sys
import tomllib
from pathlib import Path

import pytest
from typer.testing import CliRunner

from dubilant.application.browser_cookies import BrowserAvailability, BrowserCookiesConfig
from dubilant.application.browser_use_cases import ListBrowsers
from dubilant.domain.models import (
    DownloadProgress,
    DownloadRequest,
    DownloadResult,
    MediaFormat,
    MediaInfo,
)
from dubilant.presentation import cli
from dubilant.presentation.bootstrap import Services
from dubilant.presentation.gui import app as gui_app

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

    def list_browsers(self) -> tuple[BrowserAvailability, ...]:
        return (
            BrowserAvailability(
                identifier="brave",
                application_detected=True,
                default_profile_found=True,
            ),
            BrowserAvailability(
                identifier="safari",
                application_detected=None,
                default_profile_found=None,
            ),
        )


def setup_fake_services(
    monkeypatch, downloader: FakeDownloader | None = None
) -> list[BrowserCookiesConfig | None]:
    from dubilant.application.use_cases import DownloadVideo, InspectMedia, ListFormats

    downloader = downloader or FakeDownloader()
    services = Services(
        inspect_media=InspectMedia(downloader),
        list_formats=ListFormats(downloader),
        download_video=DownloadVideo(downloader),
        list_browsers=ListBrowsers(downloader),
    )
    received_configs: list[BrowserCookiesConfig | None] = []

    def fake_build_services(config: BrowserCookiesConfig | None = None) -> Services:
        received_configs.append(config)
        return services

    monkeypatch.setattr(cli, "build_services", fake_build_services)
    return received_configs


def test_help_lists_feature_commands() -> None:
    result = runner.invoke(cli.app, ["--help"])

    assert result.exit_code == 0
    assert "inspect" in result.stdout
    assert "formats" in result.stdout
    assert "download" in result.stdout
    assert "browsers" in result.stdout


def test_version_displays_package_version() -> None:
    result = runner.invoke(cli.app, ["--version"])

    pyproject = Path(__file__).resolve().parents[1] / "pyproject.toml"
    expected = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"]["version"]
    assert result.exit_code == 0
    assert result.stdout.strip() == f"dubilant {expected}"


def test_inspect_displays_normalized_metadata_and_formats(monkeypatch) -> None:
    setup_fake_services(monkeypatch)

    result = runner.invoke(cli.app, ["inspect", "https://youtu.be/example"])

    assert result.exit_code == 0
    assert "Title: Sample title" in result.stdout
    assert "Duration: 1:05" in result.stdout
    assert "18 | mp4 | 720p" in result.stdout


def test_browser_option_is_shared_by_inspect_formats_and_download(
    monkeypatch, tmp_path: Path
) -> None:
    received_configs = setup_fake_services(monkeypatch)
    commands = [
        ["inspect", "https://youtu.be/example", "--cookies-from-browser", "Brave"],
        ["formats", "https://youtu.be/example", "--cookies-from-browser", "brave"],
        [
            "download",
            "https://youtu.be/example",
            "--cookies-from-browser",
            "brave",
            "--output",
            str(tmp_path),
        ],
    ]

    for command in commands:
        result = runner.invoke(cli.app, command)
        assert result.exit_code == 0

    assert [config.browser if config is not None else None for config in received_configs] == [
        "brave",
        "brave",
        "brave",
    ]


def test_browser_cookies_are_not_enabled_by_default(monkeypatch) -> None:
    received_configs = setup_fake_services(monkeypatch)
    commands = [
        ["inspect", "https://youtu.be/example"],
        ["formats", "https://youtu.be/example"],
        ["download", "https://youtu.be/example"],
    ]

    for command in commands:
        result = runner.invoke(cli.app, command)
        assert result.exit_code == 0

    assert received_configs == [None, None, None]


def test_invalid_browser_config_is_sanitized(monkeypatch) -> None:
    setup_fake_services(monkeypatch)

    result = runner.invoke(
        cli.app,
        ["inspect", "https://youtu.be/example", "--cookies-from-browser", "brave:/private/profile"],
    )

    assert result.exit_code == 1
    assert "supported browser identifier" in result.stderr
    assert "/private/profile" not in result.stderr


def test_browsers_lists_support_detection_and_limits(monkeypatch) -> None:
    setup_fake_services(monkeypatch)

    result = runner.invoke(cli.app, ["browsers"])

    assert result.exit_code == 0
    assert "Browser | Supported by yt-dlp | App detected | Default profile found" in result.stdout
    assert "brave | yes | yes | yes" in result.stdout
    assert "safari | yes | unknown | unknown" in result.stdout
    assert "does not inspect cookies" in result.stdout
    assert "access Keyring" in result.stdout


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


def test_help_lists_the_window_command() -> None:
    result = runner.invoke(cli.app, ["--help"])

    assert result.exit_code == 0
    assert "gui" in result.stdout


def test_gui_without_tkinter_explains_in_one_line(monkeypatch: pytest.MonkeyPatch) -> None:
    # A None entry makes 'import tkinter' raise ImportError.
    monkeypatch.setitem(sys.modules, "tkinter", None)

    result = runner.invoke(cli.app, ["gui"])

    assert result.exit_code == 1
    assert result.stderr == f"{gui_app.NO_TKINTER}\n"
    assert result.stdout == ""


def test_gui_without_a_display_explains_in_one_line(monkeypatch: pytest.MonkeyPatch) -> None:
    tkinter = pytest.importorskip("tkinter")

    def no_display() -> None:
        raise tkinter.TclError("no display name and no $DISPLAY environment variable")

    monkeypatch.setattr(tkinter, "Tk", no_display)

    result = runner.invoke(cli.app, ["gui"])

    assert result.exit_code == 1
    assert result.stderr == f"{gui_app.NO_DISPLAY}\n"


@pytest.mark.skipif(sys.platform != "linux", reason="only Linux has a display variable")
def test_gui_with_the_display_variables_removed(monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("tkinter")
    monkeypatch.delenv("DISPLAY", raising=False)
    monkeypatch.delenv("WAYLAND_DISPLAY", raising=False)

    result = runner.invoke(cli.app, ["gui"])

    assert result.exit_code == 1
    assert result.stderr == f"{gui_app.NO_DISPLAY}\n"


def test_terminal_commands_do_not_load_the_window() -> None:
    check = "import sys, dubilant.presentation.cli; sys.exit('tkinter' in sys.modules)"

    subprocess.run([sys.executable, "-c", check], check=True)
