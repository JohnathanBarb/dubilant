import pytest

from dubilant.domain.errors import InvalidDownloadOptions, InvalidMediaUrl, UnsupportedPlatform
from dubilant.domain.models import QUALITY_CHOICES, DownloadRequest
from dubilant.domain.platforms import validate_media_url


@pytest.mark.parametrize(
    "url",
    [
        "https://www.youtube.com/watch?v=example",
        "https://youtu.be/example",
        "https://old.reddit.com/r/videos/comments/example/",
        "https://v.redd.it/example",
    ],
)
def test_accepts_initial_platform_urls(url: str) -> None:
    assert validate_media_url(url) == url


@pytest.mark.parametrize("url", ["", "file:///tmp/video", "https:///missing-host"])
def test_rejects_malformed_or_non_http_url(url: str) -> None:
    with pytest.raises(InvalidMediaUrl):
        validate_media_url(url)


def test_rejects_platform_outside_initial_scope() -> None:
    with pytest.raises(UnsupportedPlatform):
        validate_media_url("https://vimeo.com/example")


def test_rejects_credentials_in_media_url() -> None:
    with pytest.raises(InvalidMediaUrl):
        validate_media_url("https://user:password@youtube.com/watch?v=example")


def test_rejects_nonstandard_port() -> None:
    with pytest.raises(InvalidMediaUrl, match="standard HTTP or HTTPS port"):
        validate_media_url("https://youtube.com:8443/watch?v=example")


def test_download_request_rejects_invalid_quality() -> None:
    with pytest.raises(InvalidDownloadOptions, match="Quality must"):
        DownloadRequest("https://youtu.be/example", quality="720p;best")


def test_download_request_rejects_invalid_audio_extension() -> None:
    with pytest.raises(InvalidDownloadOptions, match="Audio format"):
        DownloadRequest("https://youtu.be/example", audio_format="mp3/../../bad")


@pytest.mark.parametrize("quality", QUALITY_CHOICES)
def test_download_request_accepts_every_listed_quality(quality: str) -> None:
    assert DownloadRequest("https://youtu.be/example", quality=quality).quality == quality


def test_quality_choices_start_with_best_and_are_the_only_ones_accepted() -> None:
    assert QUALITY_CHOICES[0] == "best"
    for quality in ("145p", "720", "best ", ""):
        with pytest.raises(InvalidDownloadOptions, match="144p, 240p"):
            DownloadRequest("https://youtu.be/example", quality=quality)
