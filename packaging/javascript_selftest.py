"""Offline proof, run inside the frozen executable, that yt-dlp can use the bundled Deno.

The smoke test starts the executable with an empty PATH. With the adapter's own options,
yt-dlp must accept the bundled Deno, load the solver scripts of yt-dlp-ejs and run them on a
tiny stand-in for YouTube's player script. Nothing touches the network.

This drives yt-dlp internals, so an upgrade of yt-dlp may require changes here; failing
loudly at build time is the point.
"""

import json
import os
from pathlib import Path

from yt_dlp import YoutubeDL
from yt_dlp.extractor.youtube.jsc._builtin.deno import DenoJCP
from yt_dlp.extractor.youtube.jsc._builtin.ejs import ScriptSource
from yt_dlp.extractor.youtube.jsc.provider import (
    JsChallengeRequest,
    JsChallengeType,
    NChallengeInput,
)
from yt_dlp.extractor.youtube.pot._director import YoutubeIEContentProviderLogger

from dubilant.infrastructure.downloaders.yt_dlp_adapter import YtDlpVideoDownloader
from dubilant.infrastructure.system.deno import bundled_deno_path

# Shaped like a player script, without any challenge function for the solver to find.
_PLAYER = "var _yt_player={};(function(g){var window=this;})(_yt_player);"


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def run(work_dir: Path) -> int:
    """Raise, and so exit non-zero, as soon as one check fails."""
    deno = bundled_deno_path()
    _require(deno is not None and deno.is_file(), f"there is no bundled Deno at {deno}")
    assert deno is not None
    # Keeps Deno's small cache out of the home directory of whoever runs the test.
    os.environ["DENO_DIR"] = str(work_dir / "deno-cache")

    options = YtDlpVideoDownloader()._base_options()
    _require("remote_components" not in options, "downloading code at run time is enabled")
    with YoutubeDL(options) as engine:
        runtime = engine._js_runtimes.get("deno")
        info = runtime.info if runtime is not None else None
        _require(info is not None and info.supported, "yt-dlp does not accept the bundled Deno")
        assert info is not None
        _require(Path(info.path) == deno, f"yt-dlp uses another Deno: {info.path}")

        extractor = engine.get_info_extractor("Youtube")
        logger = YoutubeIEContentProviderLogger(extractor, "jsc:deno")
        solver = DenoJCP(extractor, logger, {})
        _require(solver.is_available(), "yt-dlp cannot use Deno to solve challenges")
        scripts = (solver._lib_script, solver._core_script)
        for script in scripts:
            _require(
                script.source is ScriptSource.PYPACKAGE
                and script.hash == solver._ALLOWED_HASHES[script.type][script.variant],
                f"unexpected solver script: {script}",
            )

        request = JsChallengeRequest(
            JsChallengeType.N, NChallengeInput("https://www.youtube.com/player.js", ["selftest"])
        )
        output = json.loads(
            solver._run_js_runtime(solver._construct_stdin(_PLAYER, False, [request]))
        )
        # The stand-in player was parsed, rewritten and evaluated; it just solves nothing.
        _require(
            output["type"] == "result"
            and [response["type"] for response in output["responses"]] == ["error"]
            and bool(output.get("preprocessed_player")),
            f"unexpected solver output: {str(output)[:400]}",
        )

    print(f"deno {info.version} ran the yt-dlp-ejs {scripts[0].version} solver scripts")
    print("JavaScript self-test passed")
    return 0
