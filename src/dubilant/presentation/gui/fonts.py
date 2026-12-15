"""Readable text where Tk has only X11 core fonts, as in the Linux executable.

Such a Tk does not find its own default font and falls back to "fixed", a bitmap of one
small size that does not follow the desktop's scale. Scalable fonts still work when asked
for by name. Where Tk finds its default font, as on Windows, nothing here changes anything.
"""

import tkinter as tk
from tkinter import font, ttk

# The usual size of a Linux desktop's own text; in points, so Tk applies the desktop's DPI.
TEXT_POINTS = 11
STANDARD_DPI = 96
SANS_FAMILIES = ("liberation sans", "dejavu sans", "nimbus sans")
MONO_FAMILIES = ("liberation mono", "dejavu sans mono", "nimbus mono ps")
_SANS_FONTS = (
    "TkDefaultFont",
    "TkTextFont",
    "TkMenuFont",
    "TkHeadingFont",
    "TkCaptionFont",
    "TkSmallCaptionFont",
    "TkIconFont",
    "TkTooltipFont",
)
# Larger than "fixed" can be, to tell a scalable family from the fallback.
_PROBE_PIXELS = 40


def use_readable_fonts(root: tk.Tk) -> float:
    """Replace the bitmap fallback; return how much the window's pixel sizes must grow."""
    if not _uses_bitmap_fallback(root):
        return 1.0
    sans = _first_scalable(root, SANS_FAMILIES)
    if sans is None:
        return 1.0
    for name in _SANS_FONTS:
        font.nametofont(name, root=root).configure(family=sans, size=TEXT_POINTS)
    mono = _first_scalable(root, MONO_FAMILIES)
    if mono is not None:
        font.nametofont("TkFixedFont", root=root).configure(family=mono, size=TEXT_POINTS)
    scale = max(1.0, root.winfo_fpixels("1i") / STANDARD_DPI)
    # ttk keeps a row height of its own, which a larger font would overflow.
    line = font.nametofont("TkDefaultFont", root=root).metrics("linespace")
    ttk.Style(root).configure("Treeview", rowheight=line + round(4 * scale))
    return scale


def _uses_bitmap_fallback(root: tk.Tk) -> bool:
    if root.tk.call("tk", "windowingsystem") != "x11":
        return False
    return font.nametofont("TkDefaultFont", root=root).actual("family") == "fixed"


def _first_scalable(root: tk.Tk, families: tuple[str, ...]) -> str | None:
    for family in families:
        # A negative size is in pixels.
        candidate = font.Font(root=root, family=family, size=-_PROBE_PIXELS)
        if candidate.metrics("linespace") >= _PROBE_PIXELS:
            return family
    return None
