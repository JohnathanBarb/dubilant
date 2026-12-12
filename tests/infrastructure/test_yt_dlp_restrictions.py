"""Which sites the real yt-dlp may visit. Nothing here touches the network."""

import copy

import pytest
from yt_dlp import YoutubeDL
from yt_dlp.extractor.reddit import RedditIE
from yt_dlp.utils import DownloadError

from dubilant.domain.errors import MediaUnavailable, UnsupportedPlatform
from dubilant.domain.platforms import validate_media_url
from dubilant.infrastructure.downloaders import yt_dlp_adapter, yt_dlp_reddit_links
from dubilant.infrastructure.downloaders.yt_dlp_adapter import YtDlpVideoDownloader

POST = "https://www.reddit.com/r/videos/comments/abc123/a_post/"


def real_engine() -> YoutubeDL:
    """The adapter's own engine, options included."""
    return yt_dlp_adapter._engine_factory(YtDlpVideoDownloader()._base_options())


def first_extractor(engine: YoutubeDL, url: str) -> str | None:
    """The extractor yt-dlp would pick: the first loaded one that accepts the URL."""
    return next((ie.IE_NAME for ie in engine._ies.values() if ie.suitable(url)), None)


def test_only_reddit_and_youtube_extractors_load() -> None:
    with real_engine() as engine:
        names = {ie.IE_NAME for ie in engine._ies.values()}

    assert names == {
        "youtube",
        "youtube:tab",
        "youtube:playlist",
        "youtube:clip",
        "YoutubeYtBe",
        "YoutubeLivestreamEmbed",
        "Reddit",
        "dubilant:reddit:link",
    }


@pytest.mark.parametrize(
    ("url", "extractor"),
    [
        ("https://www.youtube.com/watch?v=BaW_jenozKc", "youtube"),
        ("https://m.youtube.com/watch?v=BaW_jenozKc", "youtube"),
        ("https://youtu.be/BaW_jenozKc", "youtube"),
        ("https://youtu.be/BaW_jenozKc?list=PLwiyx1dc3P2JR9N8gQaQN_BCvlSlap7re", "YoutubeYtBe"),
        ("https://www.youtube.com/shorts/BaW_jenozKc", "youtube"),
        ("https://www.youtube-nocookie.com/embed/BaW_jenozKc", "youtube"),
        ("https://www.youtube.com/playlist?list=PLwiyx1dc3P2JR9N8gQaQN_BCvlSlap7re", "youtube:tab"),
        ("https://www.youtube.com/clip/UgytZKpehg-hEMBSn3F4AaABCQ", "youtube:clip"),
        (
            "https://www.youtube.com/embed/videoseries?list=PLwiyx1dc3P2JR9N8gQaQN_BCvlSlap7re",
            "youtube:playlist",
        ),
        (
            "https://www.youtube.com/embed/live_stream?channel=UCq-Fj5jknLsUf-MWSy4_brA",
            "YoutubeLivestreamEmbed",
        ),
        (POST, "Reddit"),
        ("https://old.reddit.com/r/videos/comments/abc123/", "Reddit"),
        ("https://reddit.com/comments/abc123", "Reddit"),
        ("https://v.redd.it/zv89llsvexdz", "dubilant:reddit:link"),
        ("https://redd.it/abc123", "dubilant:reddit:link"),
        ("https://www.reddit.com/r/videos/s/AbCdEf123", "dubilant:reddit:link"),
        ("https://www.reddit.com/u/someone/s/AbCdEf123?utm=1", "dubilant:reddit:link"),
        ("https://www.reddit.com/video/zv89llsvexdz", "dubilant:reddit:link"),
    ],
)
def test_accepted_url_forms_have_an_allowed_extractor(url: str, extractor: str) -> None:
    assert validate_media_url(url) == url
    with real_engine() as engine:
        assert first_extractor(engine, url) == extractor


@pytest.mark.parametrize(
    "url",
    [
        "https://example.com/video.mp4",
        "https://vimeo.com/76979871",
        "https://www.youtube.com.example.com/watch?v=BaW_jenozKc",
        "https://reddit.com.example.com/comments/abc123",
        "https://example.com/?next=https://redd.it/abc123",
    ],
)
def test_other_sites_have_no_extractor(url: str) -> None:
    with real_engine() as engine:
        assert first_extractor(engine, url) is None


def post_result(kind: str, target: str) -> dict[str, object]:
    """What the Reddit extractor returns for a post that links somewhere else."""
    return {"_type": kind, "url": target, "title": "A post", "display_id": "abc123"}


@pytest.mark.parametrize("kind", ["url", "url_transparent"])
def test_a_reddit_post_linking_to_another_site_is_refused(
    monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    target = "https://evil.example/private-token?key=secret"
    monkeypatch.setattr(RedditIE, "_real_extract", lambda self, url: post_result(kind, target))

    with pytest.raises(UnsupportedPlatform) as failure:
        YtDlpVideoDownloader().inspect(POST)

    assert "not supported" in str(failure.value)
    assert "evil.example" not in str(failure.value)
    assert "secret" not in str(failure.value)


def test_a_handover_cannot_name_the_generic_extractor() -> None:
    result = {"_type": "url", "url": "https://example.com/x", "ie_key": "Generic"}

    with real_engine() as engine, pytest.raises(DownloadError, match="No suitable extractor"):
        engine.process_ie_result(copy.deepcopy(result), download=False)


def test_a_youtube_link_inside_a_reddit_post_still_reaches_youtube(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    target = "https://www.youtube.com/watch?v=BaW_jenozKc"
    monkeypatch.setattr(
        RedditIE, "_real_extract", lambda self, url: post_result("url_transparent", target)
    )
    visited: list[str] = []

    def fake_youtube(self: object, url: str) -> dict[str, object]:
        visited.append(url)
        return {"id": "BaW_jenozKc", "title": "video", "url": "https://media.invalid/v.mp4"}

    monkeypatch.setattr("yt_dlp.extractor.youtube.YoutubeIE._real_extract", fake_youtube)
    monkeypatch.setattr("yt_dlp.extractor.youtube.YoutubeIE._real_initialize", lambda self: None)
    monkeypatch.setattr(RedditIE, "_real_initialize", lambda self: None)

    info = YtDlpVideoDownloader().inspect(POST)

    assert visited == [target]
    assert info.extractor == "Youtube"


class Redirected:
    def __init__(self, url: str) -> None:
        self.url = url

    def close(self) -> None:
        pass


def fake_redirect(monkeypatch: pytest.MonkeyPatch, target: str) -> list[str]:
    requested: list[str] = []

    def request(self: object, url: str, *args: object, **kwargs: object) -> Redirected:
        requested.append(url)
        return Redirected(target)

    monkeypatch.setattr(
        yt_dlp_reddit_links.RedditShortLinkIE, "_request_webpage", request, raising=True
    )
    return requested


@pytest.mark.parametrize(
    "url",
    [
        "https://redd.it/abc123",
        "https://v.redd.it/zv89llsvexdz",
        "https://www.reddit.com/r/videos/s/AbCdEf123",
    ],
)
def test_short_and_share_links_are_followed_to_the_post(
    monkeypatch: pytest.MonkeyPatch, url: str
) -> None:
    requested = fake_redirect(monkeypatch, POST)
    posts: list[str] = []

    def fake_reddit(self: object, post_url: str) -> dict[str, object]:
        posts.append(post_url)
        return {"id": "abc123", "title": "video", "url": "https://media.invalid/v.mp4"}

    monkeypatch.setattr(RedditIE, "_real_extract", fake_reddit)
    monkeypatch.setattr(RedditIE, "_real_initialize", lambda self: None)

    info = YtDlpVideoDownloader().inspect(url)

    assert requested == [url]
    assert posts == [POST]
    assert info.title == "video"


@pytest.mark.parametrize(
    "target",
    [
        "https://evil.example/comments/abc123",
        "https://www.reddit.com/login/?dest=x",
        "https://redd.it/abc123",
    ],
)
def test_a_short_link_that_does_not_reach_a_post_goes_no_further(
    monkeypatch: pytest.MonkeyPatch, target: str
) -> None:
    requested = fake_redirect(monkeypatch, target)

    with (
        real_engine() as engine,
        pytest.raises(DownloadError, match="does not lead to a post"),
    ):
        engine.extract_info("https://redd.it/abc123", download=False)

    assert requested == ["https://redd.it/abc123"]


def test_a_playlist_entry_cannot_load_the_generic_extractor() -> None:
    playlist = {
        "_type": "playlist",
        "id": "list",
        "title": "list",
        "extractor": "youtube:tab",
        "extractor_key": "YoutubeTab",
        "webpage_url": "https://www.youtube.com/playlist?list=x",
        "entries": [{"_type": "url", "url": "https://example.com/x", "ie_key": "Generic"}],
    }

    with real_engine() as engine:
        with pytest.raises(DownloadError, match="No suitable extractor"):
            engine.process_ie_result(playlist, download=False)
        assert "Generic" not in engine._ies


@pytest.mark.parametrize(
    "url",
    [
        "https://WWW.YouTube.com/watch?v=BaW_jenozKc",
        "https://www.youtube.com:443/watch?v=BaW_jenozKc",
        "https://www.youtube.com./watch?v=BaW_jenozKc",
    ],
)
def test_unusual_host_spellings_are_normalized_for_the_engine(url: str) -> None:
    normalized = validate_media_url(url)

    assert normalized == "https://www.youtube.com/watch?v=BaW_jenozKc"
    with real_engine() as engine:
        assert first_extractor(engine, normalized) == "youtube"


def test_a_short_link_without_a_post_says_what_to_do(monkeypatch: pytest.MonkeyPatch) -> None:
    fake_redirect(monkeypatch, "https://www.reddit.com/login/?dest=x")

    with pytest.raises(MediaUnavailable, match="copy the full address of the post"):
        YtDlpVideoDownloader().inspect("https://redd.it/abc123")
