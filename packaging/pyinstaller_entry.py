import os
import sys
from pathlib import Path

from dubilant.presentation.cli import app

# Build-time check used by 'packaging/build.py smoke'; not a CLI command or option.
selftest_dir = os.environ.get("_DUBILANT_PACKAGING_SELFTEST")
if selftest_dir and len(sys.argv) == 1:
    import ffmpeg_selftest
    import javascript_selftest

    work_dir = Path(selftest_dir)
    sys.exit(ffmpeg_selftest.run(work_dir) or javascript_selftest.run(work_dir))

app(prog_name="dubilant")
