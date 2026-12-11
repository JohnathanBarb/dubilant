"""Non-invasive browser executable and default-profile heuristics."""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path


def detect_browser(identifier: str) -> tuple[bool | None, bool | None]:
    """Return (application detected, default profile found) without opening browser data."""
    locations = _browser_locations(identifier)
    if locations is None:
        return None, None

    executables, application_paths, profile_path, profile_children = locations
    application_detected = any(shutil.which(name) is not None for name in executables) or any(
        path.is_dir() for path in application_paths
    )
    if profile_path is None:
        return application_detected, None

    profile_found = _has_default_profile(profile_path, profile_children)
    return application_detected or profile_found, profile_found


def _browser_locations(
    identifier: str,
) -> tuple[tuple[str, ...], tuple[Path, ...], Path | None, bool] | None:
    home = Path.home()

    if sys.platform.startswith("linux"):
        config = Path(os.environ.get("XDG_CONFIG_HOME", home / ".config"))
        data = Path(os.environ.get("XDG_DATA_HOME", home / ".local/share"))
        linux_locations: dict[str, tuple[str, Path, Path | None, bool]] = {
            "brave": (
                "brave-browser",
                config / "BraveSoftware/Brave-Browser",
                config / "BraveSoftware/Brave-Browser/Default",
                False,
            ),
            "chrome": (
                "google-chrome",
                config / "google-chrome",
                config / "google-chrome/Default",
                False,
            ),
            "chromium": ("chromium", config / "chromium", config / "chromium/Default", False),
            "edge": (
                "microsoft-edge",
                config / "microsoft-edge",
                config / "microsoft-edge/Default",
                False,
            ),
            "firefox": (
                "firefox",
                data / "mozilla/firefox",
                None,
                False,
            ),
            "opera": ("opera", config / "opera", config / "opera", False),
            "vivaldi": ("vivaldi", config / "vivaldi", config / "vivaldi/Default", False),
            "whale": ("whale", config / "naver-whale", config / "naver-whale/Default", False),
        }
        result = linux_locations.get(identifier)
        if result is None:
            return None
        executable, application_path, profile_path, profile_children = result
        return (executable,), (application_path,), profile_path, profile_children

    if sys.platform == "darwin":
        support = home / "Library/Application Support"
        application_dir = Path("/Applications")
        mac_locations: dict[str, tuple[str, str, Path | None, bool]] = {
            "brave": (
                "brave-browser",
                "Brave Browser.app",
                support / "BraveSoftware/Brave-Browser/Default",
                False,
            ),
            "chrome": (
                "google-chrome",
                "Google Chrome.app",
                support / "Google/Chrome/Default",
                False,
            ),
            "chromium": ("chromium", "Chromium.app", support / "Chromium/Default", False),
            "edge": (
                "microsoft-edge",
                "Microsoft Edge.app",
                support / "Microsoft Edge/Default",
                False,
            ),
            "firefox": (
                "firefox",
                "Firefox.app",
                None,
                False,
            ),
            "opera": (
                "opera",
                "Opera.app",
                support / "com.operasoftware.Opera",
                False,
            ),
            "safari": ("safari", "Safari.app", home / "Library/Safari", False),
            "vivaldi": ("vivaldi", "Vivaldi.app", support / "Vivaldi/Default", False),
            "whale": ("whale", "Whale.app", support / "Naver/Whale/Default", False),
        }
        result = mac_locations.get(identifier)
        if result is None:
            return None
        executable, bundle, profile_path, profile_children = result
        return (executable,), (application_dir / bundle,), profile_path, profile_children

    if sys.platform in {"win32", "cygwin"}:
        local = Path(os.environ.get("LOCALAPPDATA", home / "AppData/Local"))
        roaming = Path(os.environ.get("APPDATA", home / "AppData/Roaming"))
        windows_locations: dict[str, tuple[str, Path, Path | None, bool]] = {
            "brave": (
                "brave.exe",
                local / "BraveSoftware/Brave-Browser",
                local / "BraveSoftware/Brave-Browser/User Data/Default",
                False,
            ),
            "chrome": (
                "chrome.exe",
                local / "Google/Chrome",
                local / "Google/Chrome/User Data/Default",
                False,
            ),
            "chromium": (
                "chromium.exe",
                local / "Chromium",
                local / "Chromium/User Data/Default",
                False,
            ),
            "edge": (
                "msedge.exe",
                local / "Microsoft/Edge",
                local / "Microsoft/Edge/User Data/Default",
                False,
            ),
            "firefox": (
                "firefox.exe",
                roaming / "Mozilla/Firefox",
                None,
                False,
            ),
            "opera": (
                "opera.exe",
                roaming / "Opera Software/Opera Stable",
                roaming / "Opera Software/Opera Stable",
                False,
            ),
            "vivaldi": (
                "vivaldi.exe",
                local / "Vivaldi",
                local / "Vivaldi/User Data/Default",
                False,
            ),
            "whale": (
                "whale.exe",
                local / "Naver/Naver Whale",
                local / "Naver/Naver Whale/User Data/Default",
                False,
            ),
        }
        result = windows_locations.get(identifier)
        if result is None:
            return None
        executable, application_path, profile_path, profile_children = result
        return (executable,), (application_path,), profile_path, profile_children

    return None


def _has_default_profile(path: Path, profile_children: bool) -> bool:
    try:
        if not profile_children:
            return path.is_dir()
        return path.is_dir() and any(child.is_dir() for child in path.iterdir())
    except OSError:
        return False
