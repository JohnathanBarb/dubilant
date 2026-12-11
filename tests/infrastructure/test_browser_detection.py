from pathlib import Path

from dubilant.infrastructure.system import browser_detection


def test_linux_detection_uses_executable_and_profile_metadata_only(
    monkeypatch,
    tmp_path: Path,
) -> None:
    config_home = tmp_path / "config"
    default_profile = config_home / "BraveSoftware/Brave-Browser/Default"
    default_profile.mkdir(parents=True)
    monkeypatch.setattr(browser_detection.sys, "platform", "linux")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(browser_detection.shutil, "which", lambda _: None)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config_home))

    def fail_if_read(*args, **kwargs):
        raise AssertionError("browser detection must not open browser data")

    monkeypatch.setattr(Path, "open", fail_if_read)

    assert browser_detection.detect_browser("brave") == (True, True)


def test_linux_detection_distinguishes_app_from_missing_default_profile(
    monkeypatch,
    tmp_path: Path,
) -> None:
    browser_dir = tmp_path / "config" / "google-chrome"
    browser_dir.mkdir(parents=True)
    monkeypatch.setattr(browser_detection.sys, "platform", "linux")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(browser_detection.shutil, "which", lambda _: None)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))

    assert browser_detection.detect_browser("chrome") == (True, False)


def test_unknown_platform_reports_detection_as_unavailable(monkeypatch) -> None:
    monkeypatch.setattr(browser_detection.sys, "platform", "freebsd")

    assert browser_detection.detect_browser("brave") == (None, None)
