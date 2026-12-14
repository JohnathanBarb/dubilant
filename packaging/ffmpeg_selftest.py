"""Offline proof, run inside the frozen executable, that the bundled FFmpeg works.

The smoke test starts the executable with an empty PATH. Downloads go through the real
adapter and the real yt-dlp post-processors; only the site extraction is replaced by
synthetic local files, so nothing touches the network.
"""

import copy
import json
import subprocess
from pathlib import Path

from yt_dlp import YoutubeDL

from dubilant.domain.models import DownloadRequest
from dubilant.infrastructure.downloaders.yt_dlp_adapter import YtDlpVideoDownloader
from dubilant.infrastructure.media.ffmpeg import find_bundled_ffmpeg, find_ffmpeg
from dubilant.presentation.gui.texts import AUDIO_FORMATS

# Accepted by the URL validation; the offline engine never requests it.
_URL = "https://www.youtube.com/watch?v=selftest"
# The codec expected in each audio format the window offers.
_AUDIO_CODECS = {"mp3": "mp3", "m4a": "aac", "opus": "opus", "flac": "flac", "wav": "pcm_s16le"}


class _OfflineEngine:
    """yt-dlp with the adapter's options, fed with metadata that points at local files."""

    def __init__(self, options: dict[str, object], info: dict[str, object]) -> None:
        self._engine = YoutubeDL({**options, "enable_file_urls": True})
        self._info = info

    def __enter__(self) -> "_OfflineEngine":
        return self

    def __exit__(self, *args: object) -> None:
        self._engine.close()

    def extract_info(self, url: str, download: bool = True) -> dict[str, object]:
        return copy.deepcopy(self._info)

    def download(self, url_list: list[str]) -> int:
        self._engine.process_ie_result(copy.deepcopy(self._info), download=True)
        return 0

    def prepare_filename(self, info_dict: dict[str, object]) -> str:
        return self._engine.prepare_filename(info_dict)


def _output(*command: str | Path) -> str:
    result = subprocess.run(
        command,
        capture_output=True,
        text=True,
        errors="replace",
        stdin=subprocess.DEVNULL,
        timeout=60,
        check=False,
    )
    if result.returncode != 0:
        raise RuntimeError(f"{command[0]} exited {result.returncode}: {result.stderr[-800:]}")
    return result.stdout


def _streams(ffprobe: Path, media: Path) -> dict[str, str]:
    """Map each stream type of the file to its codec name."""
    report = json.loads(_output(ffprobe, "-v", "error", "-show_streams", "-of", "json", media))
    return {stream["codec_type"]: stream["codec_name"] for stream in report["streams"]}


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def run(work_dir: Path) -> int:
    """Raise, and so exit non-zero, as soon as one check fails."""
    ffmpeg = find_ffmpeg()
    _require(
        ffmpeg is not None and ffmpeg == find_bundled_ffmpeg(),
        f"the program does not find its bundled FFmpeg (found {ffmpeg})",
    )
    assert ffmpeg is not None
    ffprobe = ffmpeg.with_name(ffmpeg.name.replace("ffmpeg", "ffprobe"))

    for program in (ffmpeg, ffprobe):
        banner = _output(program, "-version")
        _require(
            "--enable-gpl" not in banner and "--enable-nonfree" not in banner,
            f"{program.name} is not an LGPL build",
        )
        print(banner.splitlines()[0])
    encoders = _output(ffmpeg, "-hide_banner", "-encoders")
    _require("libmp3lame" in encoders, "the libmp3lame MP3 encoder is missing")

    work_dir.mkdir(parents=True, exist_ok=True)
    video = work_dir / "video.mp4"
    audio = work_dir / "audio.m4a"
    quiet = ("-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i")
    _output(ffmpeg, *quiet, "testsrc=duration=1:size=128x72:rate=10", "-c:v", "mpeg4", video)
    _output(ffmpeg, *quiet, "sine=frequency=440:duration=1", "-c:a", "aac", audio)

    info: dict[str, object] = {
        "id": "selftest",
        "title": "selftest",
        "extractor": "selftest",
        "extractor_key": "Selftest",
        "webpage_url": _URL,
        "ext": "mp4",
        "formats": [
            {
                "format_id": "audio",
                "url": audio.as_uri(),
                "ext": "m4a",
                "vcodec": "none",
                "acodec": "mp4a",
            },
            {
                "format_id": "video",
                "url": video.as_uri(),
                "ext": "mp4",
                "vcodec": "mp4v",
                "acodec": "none",
                "height": 72,
                "width": 128,
            },
        ],
    }
    downloader = YtDlpVideoDownloader(lambda options: _OfflineEngine(options, info))

    merged = downloader.download(DownloadRequest(_URL, output_dir=work_dir / "merged")).path
    streams = _streams(ffprobe, merged)
    _require(set(streams) == {"video", "audio"}, f"the merge produced {streams}")
    print(f"merged video and audio into {merged.suffix}: {streams}")

    mp3 = downloader.download(
        DownloadRequest(_URL, output_dir=work_dir / "mp3", audio_only=True, audio_format="mp3")
    ).path
    streams = _streams(ffprobe, mp3)
    _require(streams == {"audio": "mp3"}, f"the MP3 conversion produced {streams}")
    print(f"converted to {mp3.suffix}: {streams}")

    # The other formats start from the MP3, so that none of them is a plain copy.
    info["ext"] = "mp3"
    info["formats"] = [
        {"format_id": "mp3", "url": mp3.as_uri(), "ext": "mp3", "vcodec": "none", "acodec": "mp3"}
    ]
    for audio_format in AUDIO_FORMATS:
        if audio_format == "mp3":
            continue
        request = DownloadRequest(
            _URL, output_dir=work_dir / audio_format, audio_only=True, audio_format=audio_format
        )
        converted = downloader.download(request).path
        streams = _streams(ffprobe, converted)
        _require(
            streams == {"audio": _AUDIO_CODECS[audio_format]},
            f"the {audio_format} conversion produced {streams}",
        )
        print(f"converted to {converted.suffix}: {streams}")

    print("FFmpeg self-test passed")
    return 0
