import tomllib
from pathlib import Path


def test_browser_cookie_extra_is_optional_and_linux_only() -> None:
    project_file = Path(__file__).parents[1] / "pyproject.toml"
    lock_file = Path(__file__).parents[1] / "uv.lock"
    with project_file.open("rb") as file:
        project = tomllib.load(file)["project"]
    with lock_file.open("rb") as file:
        lock = tomllib.load(file)

    optional_dependencies = project["optional-dependencies"]
    assert optional_dependencies["browser-cookies"] == ["secretstorage; sys_platform == 'linux'"]
    assert all("secretstorage" not in dependency for dependency in project["dependencies"])

    locked_project = next(package for package in lock["package"] if package["name"] == "dubilant")
    assert locked_project["optional-dependencies"]["browser-cookies"] == [
        {"name": "secretstorage", "marker": "sys_platform == 'linux'"}
    ]
