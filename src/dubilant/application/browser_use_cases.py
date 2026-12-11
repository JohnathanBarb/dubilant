"""Use cases for browser capability discovery."""

from dubilant.application.browser_cookies import BrowserAvailability, BrowserCatalog


class ListBrowsers:
    """List supported browser identifiers and heuristic local availability."""

    def __init__(self, catalog: BrowserCatalog) -> None:
        self._catalog = catalog

    def execute(self) -> tuple[BrowserAvailability, ...]:
        return self._catalog.list_browsers()
