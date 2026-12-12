"""Part of the yt-dlp adapter: resolve Reddit's short and share links.

yt-dlp has no extractor for redd.it, v.redd.it or /s/ share links. It follows them with
its generic extractor, which can reach any site and is therefore not loaded here.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from yt_dlp.extractor.common import InfoExtractor
from yt_dlp.extractor.reddit import RedditIE
from yt_dlp.utils import ExtractorError

if TYPE_CHECKING:
    from yt_dlp.extractor.common import _InfoDict

NOT_A_POST = "The Reddit link does not lead to a post"


class RedditShortLinkIE(InfoExtractor):
    """Follow a Reddit link to its post and hand that over to the Reddit extractor."""

    IE_NAME = "dubilant:reddit:link"
    _VALID_URL = (
        r"https?://(?:(?:(?:v|www)\.)?redd\.it"
        r"|(?:\w+\.)?reddit\.com/(?:(?:r|u|user)/[^/?#]+/s|video))"
        r"/(?P<id>\w+)/?(?:[?#]|$)"
    )

    def _real_extract(self, url: str) -> _InfoDict:
        video_id = self._match_id(url)
        response = self._request_webpage(
            url, video_id, "Resolving Reddit link", "Unable to resolve Reddit link"
        )
        # A failed request raises; the boolean is only returned for non-fatal requests.
        if isinstance(response, bool):
            raise ExtractorError("Unable to resolve Reddit link", expected=True)
        target = response.url
        response.close()
        # Only a Reddit post may follow; anything else is never handed to an extractor.
        if not RedditIE.suitable(target):
            raise ExtractorError(NOT_A_POST, expected=True)
        return cast("_InfoDict", self.url_result(target))
