"""Validation for the platforms enabled in the initial release."""

from urllib.parse import SplitResult, urlsplit, urlunsplit

from dubilant.domain.errors import InvalidMediaUrl, UnsupportedPlatform

_YOUTUBE_HOSTS = ("youtube.com", "youtu.be", "youtube-nocookie.com")
_REDDIT_HOSTS = ("reddit.com", "redd.it")


def validate_media_url(url: str) -> str:
    """Return an HTTP(S) URL on an initially supported platform.

    The host is returned in its usual spelling (lower case, no trailing dot, no default
    port), because the engine only recognizes that one.
    """
    try:
        parsed: SplitResult = urlsplit(url)
        hostname = parsed.hostname
        port = parsed.port
    except ValueError as error:
        raise InvalidMediaUrl("The media URL is invalid.") from error

    if parsed.scheme not in {"http", "https"} or hostname is None:
        raise InvalidMediaUrl("The media URL must be an HTTP or HTTPS URL.")
    if parsed.username is not None or parsed.password is not None:
        raise InvalidMediaUrl("URLs containing credentials are not accepted.")
    if port is not None and port not in {80, 443}:
        raise InvalidMediaUrl("The media URL must use a standard HTTP or HTTPS port.")

    host = hostname.lower().rstrip(".")
    supported = any(
        host == root or host.endswith(f".{root}") for root in (*_YOUTUBE_HOSTS, *_REDDIT_HOSTS)
    )
    if not supported:
        raise UnsupportedPlatform("Only Reddit and YouTube URLs are supported in this release.")

    default_port = 443 if parsed.scheme == "https" else 80
    netloc = host if port in {None, default_port} else f"{host}:{port}"
    if netloc == parsed.netloc:
        return url
    return urlunsplit(parsed._replace(netloc=netloc))
