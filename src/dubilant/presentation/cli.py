"""Typer command-line entry point."""

from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Annotated, NoReturn
from unicodedata import category

import typer

from dubilant.application.browser_cookies import make_browser_cookies_config
from dubilant.domain.errors import DubilantError
from dubilant.domain.models import DownloadProgress, DownloadRequest, MediaFormat, MediaInfo
from dubilant.presentation.bootstrap import Services, build_services

app = typer.Typer(no_args_is_help=True)


def _version_callback(value: bool) -> None:
    if value:
        try:
            package_version = version("dubilant")
        except PackageNotFoundError:
            package_version = "unknown"
        typer.echo(f"dubilant {package_version}")
        raise typer.Exit()


@app.callback()
def main(
    show_version: Annotated[
        bool,
        typer.Option(
            "--version",
            callback=_version_callback,
            is_eager=True,
            help="Show the installed version and exit.",
        ),
    ] = False,
) -> None:
    """Inspect and download authorized media from Reddit and YouTube."""


@app.command()
def inspect(
    url: str,
    cookies_from_browser: Annotated[
        str | None,
        typer.Option(
            "--cookies-from-browser",
            help="Explicitly use cookies from a supported browser for this operation.",
        ),
    ] = None,
) -> None:
    """Show media details and available formats without downloading media."""
    try:
        services = _build_services(cookies_from_browser)
        media = services.inspect_media.execute(url)
    except DubilantError as error:
        _exit_with_error(error)

    _print_media(media)


@app.command()
def formats(
    url: str,
    cookies_from_browser: Annotated[
        str | None,
        typer.Option(
            "--cookies-from-browser",
            help="Explicitly use cookies from a supported browser for this operation.",
        ),
    ] = None,
) -> None:
    """List available formats without downloading media."""
    try:
        services = _build_services(cookies_from_browser)
        media_formats = services.list_formats.execute(url)
    except DubilantError as error:
        _exit_with_error(error)

    _print_formats(media_formats)


@app.command()
def download(
    url: str,
    quality: Annotated[
        str,
        typer.Option(help="Exact video resolution (best, 720p, 1080p, and so on)."),
    ] = "best",
    audio_only: Annotated[
        bool,
        typer.Option("--audio-only", help="Download audio only."),
    ] = False,
    audio_format: Annotated[
        str,
        typer.Option(help="Output extension for audio-only downloads (default: mp3)."),
    ] = "mp3",
    output: Annotated[
        Path,
        typer.Option("--output", help="Output directory (default: current directory)."),
    ] = Path("."),
    cookies_from_browser: Annotated[
        str | None,
        typer.Option(
            "--cookies-from-browser",
            help="Explicitly use cookies from a supported browser for this operation.",
        ),
    ] = None,
) -> None:
    """Download one media item to a local file."""
    try:
        services = _build_services(cookies_from_browser)
        request = DownloadRequest(
            url=url,
            output_dir=output,
            quality=quality,
            audio_only=audio_only,
            audio_format=audio_format,
        )
        last_percentage = -1

        def show_progress(update: DownloadProgress) -> None:
            nonlocal last_percentage
            if update.percentage is not None:
                rounded_percentage = int(update.percentage)
                if rounded_percentage == last_percentage:
                    return
                last_percentage = rounded_percentage
            else:
                rounded_percentage = None

            details = [
                f"{rounded_percentage}%" if rounded_percentage is not None else "Downloading"
            ]
            if update.speed_bytes_per_second is not None:
                details.append(f"{_format_bytes(update.speed_bytes_per_second)}/s")
            if update.downloaded_bytes is not None:
                total = _format_bytes(update.total_bytes) if update.total_bytes is not None else "?"
                details.append(f"{_format_bytes(update.downloaded_bytes)} / {total}")
            if update.eta_seconds is not None:
                details.append(f"ETA {update.eta_seconds}s")
            typer.echo("\r" + " | ".join(details), err=True, nl=False)
            if rounded_percentage == 100:
                typer.echo(err=True)

        result = services.download_video.execute(request, show_progress)
    except DubilantError as error:
        _exit_with_error(error)

    typer.echo(f"Downloaded to: {_safe_terminal_text(str(result.path))}")


@app.command()
def browsers() -> None:
    """List yt-dlp-supported browsers and non-invasive local detection hints."""
    services = build_services()
    browser_list = services.list_browsers.execute()
    typer.echo("Browser | Supported by yt-dlp | App detected | Default profile found")
    for browser in browser_list:
        typer.echo(
            " | ".join(
                (
                    _safe_terminal_text(browser.identifier),
                    _yes_no(browser.supported_by_yt_dlp),
                    _yes_no_unknown(browser.application_detected),
                    _yes_no_unknown(browser.default_profile_found),
                )
            )
        )
    typer.echo(
        "Detection checks executable and profile paths only; it does not inspect cookies, "
        "access Keyring, or verify decryption."
    )


def _build_services(browser: str | None) -> Services:
    """Build services with an optional, validated, per-command browser source."""
    browser_cookies = make_browser_cookies_config(browser) if browser is not None else None
    return build_services(browser_cookies)


def _yes_no(value: bool) -> str:
    return "yes" if value else "no"


def _yes_no_unknown(value: bool | None) -> str:
    if value is None:
        return "unknown"
    return _yes_no(value)


def _exit_with_error(error: DubilantError) -> NoReturn:
    typer.echo(f"Error: {_safe_terminal_text(str(error))}", err=True)
    raise typer.Exit(code=1) from error


def _print_media(media: MediaInfo) -> None:
    typer.echo(f"Title: {_safe_terminal_text(media.title)}")
    typer.echo(f"Platform: {_safe_terminal_text(media.extractor)}")
    typer.echo(f"Duration: {_format_duration(media.duration_seconds)}")
    uploader = _safe_terminal_text(media.uploader) if media.uploader is not None else "Unknown"
    availability = (
        _safe_terminal_text(media.availability) if media.availability is not None else "Unknown"
    )
    typer.echo(f"Uploader: {uploader}")
    typer.echo(f"Availability: {availability}")
    typer.echo(f"Formats: {len(media.formats)}")
    _print_formats(media.formats)


def _print_formats(media_formats: tuple[MediaFormat, ...]) -> None:
    if not media_formats:
        typer.echo("No format information is available.")
        return
    typer.echo("ID | Extension | Resolution | Video | Audio | Approx. size")
    for media_format in media_formats:
        typer.echo(
            " | ".join(
                (
                    _safe_terminal_text(media_format.format_id),
                    _safe_terminal_text(media_format.extension or "?"),
                    _safe_terminal_text(media_format.resolution or "?"),
                    _safe_terminal_text(media_format.video_codec or "?"),
                    _safe_terminal_text(media_format.audio_codec or "?"),
                    _format_bytes(media_format.filesize_bytes),
                )
            )
        )


def _safe_terminal_text(value: str) -> str:
    """Render control and formatting characters visibly instead of executing them."""
    escaped: list[str] = []
    for character in value:
        codepoint = ord(character)
        unicode_category = category(character)
        if unicode_category.startswith("C") or unicode_category in {"Zl", "Zp"}:
            if codepoint <= 0xFF:
                escaped.append(f"\\x{codepoint:02x}")
            elif codepoint <= 0xFFFF:
                escaped.append(f"\\u{codepoint:04x}")
            else:
                escaped.append(f"\\U{codepoint:08x}")
        else:
            escaped.append(character)
    return "".join(escaped)


def _format_duration(seconds: float | None) -> str:
    if seconds is None:
        return "Unknown"
    total_seconds = int(seconds)
    hours, remainder = divmod(total_seconds, 3600)
    minutes, seconds_remainder = divmod(remainder, 60)
    return (
        f"{hours}:{minutes:02d}:{seconds_remainder:02d}"
        if hours
        else f"{minutes}:{seconds_remainder:02d}"
    )


def _format_bytes(size: int | float | None) -> str:
    if size is None:
        return "?"
    amount = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if amount < 1000 or unit == "TB":
            return f"{amount:.1f} {unit}"
        amount /= 1000
    return "?"
