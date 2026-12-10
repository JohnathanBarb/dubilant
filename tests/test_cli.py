from typer.testing import CliRunner

from dubilant.presentation.cli import app

runner = CliRunner()


def test_help_displays_command_usage() -> None:
    result = runner.invoke(app, ["--help"])

    assert result.exit_code == 0
    assert "Usage:" in result.stdout
    assert "--version" in result.stdout


def test_version_displays_package_version() -> None:
    result = runner.invoke(app, ["--version"])

    assert result.exit_code == 0
    assert result.stdout.strip() == "dubilant 0.1.0"
