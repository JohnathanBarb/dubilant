"""FFmpeg discovery for operations that require media processing."""

from pathlib import Path
from shutil import which


def find_ffmpeg() -> Path | None:
    """Return the FFmpeg executable path when it is available on PATH."""
    executable = which("ffmpeg")
    return Path(executable) if executable is not None else None
