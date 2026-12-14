"""Windows only: open the window without a terminal.

Built as the windowed program dubilant-gui.exe. It starts the dubilant.exe next to it with
the fixed argument 'gui' and exits. It takes no input and never uses a shell.
"""

import ctypes
import os
import subprocess
import sys
from pathlib import Path

PROGRAM_NAME = "dubilant.exe"
# Set by 'packaging/build.py smoke': wait for the program and return its exit code.
SELFTEST_VARIABLE = "_DUBILANT_GUI_SELFTEST"
SELFTEST_TIMEOUT_SECONDS = 90
MISSING_PROGRAM = (
    "Não encontrei o arquivo dubilant.exe.\n"
    "Deixe o dubilant-gui.exe na mesma pasta que o dubilant.exe."
)


def program_path() -> Path:
    return Path(sys.executable).with_name(PROGRAM_NAME)


def show_message(text: str) -> None:
    if sys.platform == "win32":
        error_icon = 0x10
        ctypes.windll.user32.MessageBoxW(None, text, "dubilant", error_icon)


def main() -> int:
    program = program_path()
    if not program.is_file():
        show_message(MISSING_PROGRAM)
        return 1
    if sys.platform == "win32":
        # The launcher's own temporary folder must not become the program's DLL folder.
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    process = subprocess.Popen(
        [str(program), "gui"],
        # The program is another PyInstaller executable and must unpack itself.
        env={**os.environ, "PYINSTALLER_RESET_ENVIRONMENT": "1"},
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if os.environ.get(SELFTEST_VARIABLE) == "1":
        return process.wait(timeout=SELFTEST_TIMEOUT_SECONDS)
    return 0


if __name__ == "__main__":
    sys.exit(main())
