import tomllib
from importlib.metadata import requires, version
from pathlib import Path

import pytest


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


@pytest.mark.parametrize("package", ["pyinstaller", "deno"])
def test_build_tools_are_build_only_dependencies(package: str) -> None:
    project_file = Path(__file__).parents[1] / "pyproject.toml"
    lock_file = Path(__file__).parents[1] / "uv.lock"
    with project_file.open("rb") as file:
        project = tomllib.load(file)
    with lock_file.open("rb") as file:
        lock = tomllib.load(file)

    assert project["dependency-groups"]["build"] == ["deno==2.9.8", "pyinstaller>=6.22,<7"]
    declared = [
        *project["project"]["dependencies"],
        *(
            dependency
            for extra in project["project"]["optional-dependencies"].values()
            for dependency in extra
        ),
        *(
            dependency
            for group_name, group in project["dependency-groups"].items()
            if group_name != "build"
            for dependency in group
        ),
    ]
    assert all(not dependency.lower().startswith(package) for dependency in declared)

    locked_project = next(package for package in lock["package"] if package["name"] == "dubilant")
    assert {"name": package} in locked_project["dev-dependencies"]["build"]
    for dependencies in (
        locked_project["dependencies"],
        *locked_project["optional-dependencies"].values(),
        locked_project["dev-dependencies"]["dev"],
    ):
        assert all(dependency["name"] != package for dependency in dependencies)


def requirement(package: str, name: str, extra: str) -> str:
    """The requirement that an extra of an installed package declares for name."""
    return next(
        line.split(";")[0].strip()
        for line in requires(package) or []
        if line.startswith(name) and line.endswith(f"extra == '{extra}'")
    )


def test_solver_scripts_and_deno_match_what_the_locked_yt_dlp_pins() -> None:
    root = Path(__file__).parents[1]
    with (root / "pyproject.toml").open("rb") as file:
        project = tomllib.load(file)
    with (root / "uv.lock").open("rb") as file:
        locked = {package["name"]: package["version"] for package in tomllib.load(file)["package"]}

    ejs = requirement("yt-dlp", "yt-dlp-ejs", "default")
    assert ejs == f"yt-dlp-ejs=={version('yt-dlp-ejs')}"
    assert ejs in project["project"]["dependencies"]
    assert locked["yt-dlp-ejs"] == version("yt-dlp-ejs")

    deno = requirement("yt-dlp", "deno", "pin-deno")
    assert deno in project["dependency-groups"]["build"]
    assert deno == f"deno=={locked['deno']}"
