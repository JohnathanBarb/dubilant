"""Tests for the pure helpers of ``packaging/build.py`` (no binary is built)."""

import importlib.util
import subprocess
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[1]


def load_build_module() -> ModuleType:
    spec = importlib.util.spec_from_file_location(
        "dubilant_packaging_build", ROOT / "packaging" / "build.py"
    )
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


build = load_build_module()


def test_smoke_environment_drops_variables_that_force_terminal_output() -> None:
    base = {
        "PATH": "/usr/bin",
        "HOME": "/home/runner",
        "GITHUB_ACTIONS": "true",
        "FORCE_COLOR": "1",
        "PY_COLORS": "1",
        "CLICOLOR_FORCE": "1",
        "TTY_COMPATIBLE": "1",
        "TTY_INTERACTIVE": "1",
        "LINES": "50",
    }

    environment = build.smoke_environment(base)

    for name in ("GITHUB_ACTIONS", "FORCE_COLOR", "PY_COLORS", "CLICOLOR_FORCE"):
        assert name not in environment
    for name in build.SMOKE_UNSET_VARIABLES:
        assert name not in environment
    assert environment["PATH"] == "/usr/bin"
    assert environment["HOME"] == "/home/runner"


def test_smoke_environment_forces_plain_deterministic_output() -> None:
    environment = build.smoke_environment(
        {"NO_COLOR": "", "COLUMNS": "40", "TERM": "xterm-256color"}
    )

    assert environment["NO_COLOR"] == "1"
    assert environment["COLUMNS"] == "200"
    assert environment["TERM"] == "dumb"
    assert environment["PYTHONIOENCODING"] == "utf-8"
    assert environment["_TYPER_FORCE_DISABLE_TERMINAL"] == "1"


def test_smoke_environment_does_not_modify_its_input() -> None:
    base = {"GITHUB_ACTIONS": "true", "PATH": "/usr/bin"}

    build.smoke_environment(base)

    assert base == {"GITHUB_ACTIONS": "true", "PATH": "/usr/bin"}


def test_strip_ansi_restores_the_usage_line_of_colored_help() -> None:
    colored = (
        "\x1b[1m \x1b[0m\x1b[1mUsage: \x1b[0m\x1b[1mdubilant [OPTIONS] COMMAND\x1b[0m\n"
        "\x1b[36m--help\x1b[0m"
    )

    assert "Usage: dubilant" in build.strip_ansi(colored)
    assert "--help" in build.strip_ansi(colored)
    assert "\x1b" not in build.strip_ansi(colored)


def test_run_executable_passes_the_plain_environment_to_the_subprocess(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("FORCE_COLOR", "1")
    monkeypatch.setenv("PY_COLORS", "1")
    captured: dict[str, Any] = {}

    def fake_run(command: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        captured["command"] = command
        captured["env"] = kwargs["env"]
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(build.subprocess, "run", fake_run)

    executable = Path("fake") / "dubilant"

    build.run_executable(executable, "--help")

    assert captured["command"] == [str(executable), "--help"]
    for name in ("GITHUB_ACTIONS", "FORCE_COLOR", "PY_COLORS"):
        assert name not in captured["env"]
    assert captured["env"]["NO_COLOR"] == "1"
