import os
import sys
from pathlib import Path

from dubilant.presentation.cli import app

arguments = sys.argv[1:]

# Build-time checks used by 'packaging/build.py smoke'; not CLI commands or options.
selftest_dir = os.environ.get("_DUBILANT_PACKAGING_SELFTEST")
if not arguments and selftest_dir:
    import ffmpeg_selftest
    import javascript_selftest

    work_dir = Path(selftest_dir)
    sys.exit(ffmpeg_selftest.run(work_dir) or javascript_selftest.run(work_dir))
# 'gui' too, because that is what the Windows launcher passes.
if arguments in ([], ["gui"]) and os.environ.get("_DUBILANT_GUI_SELFTEST") == "1":
    import gui_selftest

    sys.exit(gui_selftest.run())

if arguments:
    app(prog_name="dubilant")
else:
    # A double-clicked executable has no arguments: open the window.
    app(args=["gui"], prog_name="dubilant")
