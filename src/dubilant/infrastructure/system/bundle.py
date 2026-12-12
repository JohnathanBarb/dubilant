"""Locate the files shipped inside the standalone executable."""

import sys
from pathlib import Path


def bundle_root() -> Path | None:
    """Return the unpacked bundle directory when running as the standalone executable."""
    root = getattr(sys, "_MEIPASS", None)
    if not getattr(sys, "frozen", False) or root is None:
        return None
    return Path(root)
