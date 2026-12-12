"""FFmpeg discovery for operations that require media processing."""

import sys
from pathlib import Path
from shutil import which


def find_bundled_ffmpeg() -> Path | None:
    """Return the FFmpeg shipped inside the standalone executable, if running as one."""
    bundle_root = getattr(sys, "_MEIPASS", None)
    if not getattr(sys, "frozen", False) or bundle_root is None:
        return None
    name = "ffmpeg.exe" if sys.platform == "win32" else "ffmpeg"
    executable = Path(bundle_root) / "ffmpeg" / "bin" / name
    return executable if executable.is_file() else None


def find_ffmpeg() -> Path | None:
    """Return the bundled FFmpeg if there is one, otherwise the one available on PATH."""
    bundled = find_bundled_ffmpeg()
    if bundled is not None:
        return bundled
    executable = which("ffmpeg")
    return Path(executable) if executable is not None else None
