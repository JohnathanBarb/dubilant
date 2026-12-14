"""Well-known folders of the user's account."""

from pathlib import Path


def default_download_directory() -> Path:
    """The user's Downloads folder when it exists, otherwise the home folder."""
    home = Path.home()
    downloads = home / "Downloads"
    return downloads if downloads.is_dir() else home
