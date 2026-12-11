"""Application-owned browser cookie configuration and discovery contract."""

import re
from typing import Protocol

from pydantic import BaseModel, ConfigDict, field_validator

from dubilant.domain.errors import InvalidBrowserConfiguration

_BROWSER_ID_PATTERN = re.compile(r"^[a-z0-9-]+$")


class BrowserCookiesConfig(BaseModel):
    """Optional per-operation browser cookie source."""

    model_config = ConfigDict(frozen=True)

    browser: str

    @field_validator("browser")
    @classmethod
    def validate_browser_identifier(cls, value: str) -> str:
        normalized = value.strip().lower()
        if not normalized or _BROWSER_ID_PATTERN.fullmatch(normalized) is None:
            raise ValueError("Expected one browser identifier.")
        return normalized


def make_browser_cookies_config(browser: str) -> BrowserCookiesConfig:
    """Build validated config while keeping Pydantic details out of the CLI."""
    try:
        return BrowserCookiesConfig(browser=browser)
    except ValueError as error:
        raise InvalidBrowserConfiguration(
            "Browser must be a supported browser identifier. Run 'dubilant browsers' to list them."
        ) from error


class BrowserAvailability(BaseModel):
    """Best-effort, non-invasive view of browser support and local presence."""

    model_config = ConfigDict(frozen=True)

    identifier: str
    supported_by_yt_dlp: bool = True
    application_detected: bool | None
    default_profile_found: bool | None


class BrowserCatalog(Protocol):
    """Application port for listing supported browsers and local detection hints."""

    def list_browsers(self) -> tuple[BrowserAvailability, ...]:
        """List supported identifiers with non-invasive detection hints."""
