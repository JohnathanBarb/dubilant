import os
import sys
from pathlib import Path

from dubilant.presentation.cli import app

# Build-time check used by 'packaging/build.py smoke'; not a CLI command or option.
selftest_dir = os.environ.get("_DUBILANT_PACKAGING_SELFTEST")
if selftest_dir and len(sys.argv) == 1:
    from ffmpeg_selftest import run

    sys.exit(run(Path(selftest_dir)))

app(prog_name="dubilant")
