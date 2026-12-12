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


def test_pyinstaller_is_a_build_only_dependency() -> None:
    project_file = Path(__file__).parents[1] / "pyproject.toml"
    lock_file = Path(__file__).parents[1] / "uv.lock"
    with project_file.open("rb") as file:
        project = tomllib.load(file)
    with lock_file.open("rb") as file:
        lock = tomllib.load(file)

    assert project["dependency-groups"]["build"] == ["pyinstaller>=6.22,<7"]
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
    assert all("pyinstaller" not in dependency.lower() for dependency in declared)

    locked_project = next(package for package in lock["package"] if package["name"] == "dubilant")
    assert locked_project["dev-dependencies"]["build"] == [{"name": "pyinstaller"}]
    assert all(dependency["name"] != "pyinstaller" for dependency in locked_project["dependencies"])
    assert "pyinstaller" not in str(locked_project["optional-dependencies"])
    assert "pyinstaller" not in str(locked_project["dev-dependencies"]["dev"])
