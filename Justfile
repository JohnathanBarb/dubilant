# Common development commands. `just` lists them.
# Without Just installed, `uv sync` provides it: `uv run just <recipe>`.

set windows-shell := ["powershell.exe", "-NoLogo", "-NoProfile", "-Command"]

executable := if os_family() == "windows" { "dist/dubilant.exe" } else { "dist/dubilant" }

# List the commands
default:
    @just --list

# Install the locked development dependencies
setup:
    uv sync --locked

# Open the window (the Python needs Tkinter; see the README)
gui:
    uv run dubilant gui

# Run the terminal program, e.g. just run --help
[unix]
[positional-arguments]
run *args:
    uv run dubilant "$@"

# Run the tests; extra arguments go to pytest
[unix]
[positional-arguments]
test *args:
    uv run pytest "$@"

# Run the tests; extra arguments go to pytest
[windows]
test *args:
    uv run pytest {{ args }}

# Check the code with Ruff
lint:
    uv run ruff check .

# Format the code
format:
    uv run ruff format .

# Check the formatting without changing files
format-check:
    uv run ruff format --check .

# Apply Ruff's fixes, then format
fix:
    uv run ruff check --fix .
    uv run ruff format .

# Check the types with Pyrefly
typecheck:
    uv run pyrefly check

# Run every check that CI runs
check: lint format-check typecheck test

# Install what building the executable needs
[linux]
setup-build:
    uv sync --locked --group build --extra browser-cookies

# Install what building the executable needs
[windows]
setup-build:
    uv sync --locked --group build

# Build the executable and test it (needs a display)
[linux]
[windows]
binary: setup-build
    uv run --no-sync python packaging/build.py fetch-ffmpeg
    uv run --no-sync python packaging/build.py build --dist-dir dist --work-dir build
    uv run --no-sync python packaging/build.py smoke {{ executable }}

# Build the executable and create the release archive
[linux]
[windows]
package: binary
    uv run --no-sync python packaging/build.py package {{ executable }} --out-dir release

# Check that the built executable runs on glibc 2.35
[linux]
glibc: binary
    uv run --no-sync python packaging/build.py glibc dist/dubilant --max 2.35
