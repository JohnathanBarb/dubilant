"""Deno discovery: the JavaScript runtime yt-dlp needs for YouTube (ADR 006)."""

import sys
from pathlib import Path

from dubilant.infrastructure.system.bundle import bundle_root


def bundled_deno_path() -> Path | None:
    """Return where the standalone executable unpacks its Deno; None for source installs.

    The standalone executable always uses this exact path, even if the file were missing:
    yt-dlp's own lookup searches PATH and, on Windows, the current directory.
    """
    root = bundle_root()
    if root is None:
        return None
    return root / "deno" / ("deno.exe" if sys.platform == "win32" else "deno")
