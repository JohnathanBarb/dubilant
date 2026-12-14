"""On GitHub Actions, repeat each failed test as an annotation on the run page.

Annotations of a public repository can be read without signing in; the job log cannot.
"""

import os

import pytest

MESSAGE_LIMIT = 2000


def _escape(text: str) -> str:
    """Encode the characters that would end or split a workflow command."""
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def pytest_terminal_summary(terminalreporter: pytest.TerminalReporter) -> None:
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return
    for outcome in ("failed", "error"):
        for report in terminalreporter.stats.get(outcome, []):
            title = _escape(report.nodeid).replace(":", "%3A").replace(",", "%2C")
            terminalreporter.write_line(f"::error title={title}::{_escape(_summary(report))}")


def _summary(report: pytest.TestReport | pytest.CollectReport) -> str:
    """The exception and where it was raised; else the end of what pytest printed."""
    crash = getattr(report.longrepr, "reprcrash", None)
    if crash is None:
        return report.longreprtext[-MESSAGE_LIMIT:]
    # The first lines of an exception message name the cause.
    return f"{crash.path}:{crash.lineno}: {crash.message}"[:MESSAGE_LIMIT]
