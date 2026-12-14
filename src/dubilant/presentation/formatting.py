"""Text formatting shared by the terminal commands and the window."""

from unicodedata import category


def safe_terminal_text(value: str) -> str:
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


def format_duration(seconds: float | None) -> str:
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


def format_bytes(size: int | float | None) -> str:
    if size is None:
        return "?"
    amount = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if amount < 1000 or unit == "TB":
            return f"{amount:.1f} {unit}"
        amount /= 1000
    return "?"
