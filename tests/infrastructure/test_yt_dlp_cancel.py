"""Cancelled and failed downloads: fake engines, plus yt-dlp against a local server."""

from __future__ import annotations

import os
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, Thread

import pytest
from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError

from dubilant.domain.errors import (
    DownloadCancelled,
    DownloadFailed,
    DubilantError,
    OutputAlreadyExists,
    OutputDirectoryError,
)
from dubilant.domain.models import DownloadProgress, DownloadRequest
from dubilant.infrastructure.downloaders import yt_dlp_adapter
from dubilant.infrastructure.downloaders.yt_dlp_adapter import YtDlpVideoDownloader

URL = "https://youtu.be/example"
PARTIAL_NAMES = (
    "sample.mp4.part",
    "sample.mp4.part-Frag3.part",
    "sample.mp4.ytdl",
    "sample.f137.mp4",
    "sample.temp.mp4",
)
OTHER_NAMES = ("other.mp4.part", "sample2.mp4", "sample", "notes.txt")
# Named after the media, but nothing yt-dlp writes: another program's files.
FOREIGN_NAMES = ("sample.pt.srt", "sample.txt", "sample.info.json", "sample.cut.mp4")


class InterruptedEngine:
    """Writes partial files, then reports progress the way yt-dlp does."""

    def __init__(
        self,
        options: dict[str, object],
        output_dir: Path,
        cancel: Event,
        hook_name: str,
        error: Exception | None,
        downloads: list[str],
        foreign: tuple[str, ...],
    ) -> None:
        self.foreign = foreign
        self.params = options
        self.output_dir = output_dir
        self.cancel = cancel
        self.hook_name = hook_name
        self.error = error
        self.downloads = downloads

    def __enter__(self) -> InterruptedEngine:
        return self

    def __exit__(self, *args: object) -> bool:
        return False

    def extract_info(self, url: str, download: bool = True) -> dict[str, object]:
        return {"title": "sample", "formats": [{"vcodec": "avc1", "acodec": "mp4a"}]}

    def prepare_filename(self, info_dict: dict[str, object]) -> str:
        return str(self.output_dir / "sample.mp4")

    def download(self, url_list: list[str]) -> int:
        self.downloads.extend(url_list)
        for name in PARTIAL_NAMES:
            (self.output_dir / name).write_bytes(b"partial")
        for name in self.foreign:
            (self.output_dir / name).write_bytes(b"theirs")
        self.cancel.set()
        if self.error is not None:
            raise self.error
        hooks = self.params.get(self.hook_name)
        assert isinstance(hooks, list) and hooks
        for hook in hooks:
            hook({"status": "downloading", "downloaded_bytes": 1, "total_bytes": 10})
        raise AssertionError("the hook did not stop the engine")


def interrupted_downloader(
    output_dir: Path,
    cancel: Event,
    hook_name: str = "progress_hooks",
    error: Exception | None = None,
    downloads: list[str] | None = None,
    foreign: tuple[str, ...] = (),
) -> YtDlpVideoDownloader:
    started = downloads if downloads is not None else []
    return YtDlpVideoDownloader(
        lambda options: InterruptedEngine(
            options, output_dir, cancel, hook_name, error, started, foreign
        )
    )


def names(directory: Path) -> set[str]:
    return {path.name for path in directory.iterdir()}


@pytest.mark.parametrize("hook_name", ["progress_hooks", "postprocessor_hooks"])
def test_cancel_removes_only_the_files_of_this_download(tmp_path: Path, hook_name: str) -> None:
    for name in OTHER_NAMES:
        (tmp_path / name).write_bytes(b"keep")
    cancel = Event()
    updates: list[DownloadProgress] = []
    downloader = interrupted_downloader(tmp_path, cancel, hook_name)

    with pytest.raises(DownloadCancelled):
        downloader.download(DownloadRequest(URL, output_dir=tmp_path), updates.append, cancel)

    assert names(tmp_path) == set(OTHER_NAMES)
    assert updates == []


@pytest.mark.parametrize("error", [DownloadError("HTTP Error 403"), OSError("disk gone")])
def test_an_engine_error_after_cancel_is_part_of_cancelling(
    tmp_path: Path, error: Exception
) -> None:
    cancel = Event()
    downloader = interrupted_downloader(tmp_path, cancel, error=error)

    with pytest.raises(DownloadCancelled):
        downloader.download(DownloadRequest(URL, output_dir=tmp_path), cancel=cancel)

    assert names(tmp_path) == set()


def test_cancel_before_the_transfer_never_starts_it(tmp_path: Path) -> None:
    cancel = Event()
    cancel.set()
    downloads: list[str] = []
    downloader = interrupted_downloader(tmp_path, cancel, downloads=downloads)

    with pytest.raises(DownloadCancelled):
        downloader.download(DownloadRequest(URL, output_dir=tmp_path), cancel=cancel)

    assert downloads == []
    assert names(tmp_path) == set()


def test_cancel_never_removes_a_file_that_was_already_there(tmp_path: Path) -> None:
    (tmp_path / "sample.mp4.part").write_bytes(b"older attempt")
    downloader = interrupted_downloader(tmp_path, Event())

    with pytest.raises(OutputAlreadyExists):
        downloader.download(DownloadRequest(URL, output_dir=tmp_path), cancel=Event())

    assert (tmp_path / "sample.mp4.part").read_bytes() == b"older attempt"


def test_cancel_reports_partial_files_it_could_not_remove(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(path: Path, missing_ok: bool = False) -> None:
        raise PermissionError(f"{path.name} is in use")

    monkeypatch.setattr(Path, "unlink", refuse)
    cancel = Event()
    downloader = interrupted_downloader(tmp_path, cancel)

    with pytest.raises(OutputDirectoryError, match="could not be removed.*sample.mp4.part"):
        downloader.download(DownloadRequest(URL, output_dir=tmp_path), cancel=cancel)


def test_cancel_keeps_files_another_program_created_during_the_download(
    tmp_path: Path,
) -> None:
    cancel = Event()
    downloader = interrupted_downloader(tmp_path, cancel, foreign=FOREIGN_NAMES)

    with pytest.raises(DownloadCancelled):
        downloader.download(DownloadRequest(URL, output_dir=tmp_path), cancel=cancel)

    assert names(tmp_path) == set(FOREIGN_NAMES)


def test_a_broken_link_stops_the_download_before_it_starts_and_is_kept(tmp_path: Path) -> None:
    link = tmp_path / "sample.mp4"
    try:
        link.symlink_to(tmp_path / "missing")
    except OSError:
        pytest.skip("This system does not let the test create links.")
    downloads: list[str] = []
    downloader = interrupted_downloader(tmp_path, Event(), downloads=downloads)

    with pytest.raises(OutputAlreadyExists, match="sample.mp4"):
        downloader.download(DownloadRequest(URL, output_dir=tmp_path), cancel=Event())

    assert downloads == []
    assert link.is_symlink()


@pytest.mark.parametrize(
    "name",
    [
        "Clip [id].mp4",
        "clip [ID].MP4.part",
        "Clip [id].f137.mp4",
        "Clip [id].fhls.audio.1.mp4.part-Frag12.part",
        "Clip [id].f251.webm.ytdl",
        "Clip [id].f137.temp.mp4",
        "Clip [id].orig.webm",
        "Clip [id].temp.opus",
        "Clip [id].flac",
        "Clip [id].mkv",
    ],
)
def test_the_names_yt_dlp_writes_are_recognized(name: str) -> None:
    info: dict[str, object] = {
        "formats": [
            {"format_id": "hls.audio.1", "ext": "mp4"},
            {"format_id": "251", "ext": "webm"},
        ]
    }

    for audio_format in ("opus", "flac"):
        pattern = yt_dlp_adapter._engine_file_names("Clip [id]", info, audio_format)
        if not name.endswith(("opus", "flac")) or name.endswith(audio_format):
            assert pattern.fullmatch(name)


FRAGMENT = b"x" * 200_000
FRAGMENTS = 5


class FragmentHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Content-Length", str(len(FRAGMENT)))
        self.end_headers()
        try:
            self.wfile.write(FRAGMENT)
        except ConnectionError:
            pass  # The cancelled download closed the connection.

    def log_message(self, format: str, *args: object) -> None:
        del format, args


@pytest.fixture
def fragment_server() -> Iterator[str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), FragmentHandler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}/"
    server.shutdown()
    server.server_close()


class SilentAfterFirstHandler(FragmentHandler):
    """Sends the first fragment and then never answers again."""

    def do_GET(self) -> None:
        server = self.server
        assert isinstance(server, SilentServer)
        server.requested.append(self.path)
        if self.path == "/part0":
            super().do_GET()
            return
        server.cancel.set()
        server.release.wait(10)


class SilentServer(ThreadingHTTPServer):
    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), SilentAfterFirstHandler)
        self.requested: list[str] = []
        self.cancel = Event()
        self.release = Event()


@pytest.fixture
def silent_server() -> Iterator[SilentServer]:
    server = SilentServer()
    Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.release.set()
    server.shutdown()
    server.server_close()


class LocalFragmentEngine:
    """yt-dlp's real fragment downloader, fed a fixed description of local fragments."""

    def __init__(self, options: dict[str, object], base_url: str) -> None:
        # An empty proxy keeps the requests on this machine whatever the environment says.
        self._engine = YoutubeDL({**options, "proxy": ""})
        self._info: dict[str, object] = {
            "id": "abc123",
            "title": "sample",
            "extractor": "youtube",
            "extractor_key": "Youtube",
            "webpage_url": URL,
            "formats": [
                {
                    "format_id": "dash",
                    "ext": "mp4",
                    "protocol": "http_dash_segments",
                    "url": f"{base_url}manifest",
                    "fragment_base_url": base_url,
                    "fragments": [{"path": f"part{index}"} for index in range(FRAGMENTS)],
                    "vcodec": "avc1",
                    "acodec": "mp4a",
                }
            ],
        }

    def __enter__(self) -> LocalFragmentEngine:
        return self

    def __exit__(self, *args: object) -> bool:
        self._engine.close()
        return False

    def extract_info(self, url: str, download: bool = True) -> dict[str, object]:
        return dict(self._info)

    def prepare_filename(self, info_dict: dict[str, object]) -> str:
        return self._engine.prepare_filename(info_dict)

    def download(self, url_list: list[str]) -> int:
        self._engine.process_ie_result(dict(self._info), download=True)
        return 0


def test_cancel_with_a_silent_server_does_not_wait_for_every_fragment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, silent_server: SilentServer
) -> None:
    """No data means no progress hook: the cancel has to be seen between two requests."""
    monkeypatch.setattr(yt_dlp_adapter, "find_ffmpeg", lambda: None)
    base_url = f"http://127.0.0.1:{silent_server.server_address[1]}/"
    output_dir = tmp_path.resolve() / "out"
    downloader = YtDlpVideoDownloader(
        lambda options: LocalFragmentEngine({**options, "socket_timeout": 0.5}, base_url)
    )

    with pytest.raises(DownloadCancelled):
        downloader.download(
            DownloadRequest(URL, output_dir=output_dir), cancel=silent_server.cancel
        )

    assert silent_server.requested == ["/part0", "/part1"]
    assert names(output_dir) == set()


def open_files_below(directory: Path) -> list[str]:
    """Files still open in this process; only Linux can be asked."""
    descriptors = Path("/proc/self/fd")
    if not descriptors.is_dir():
        return []
    opened: list[str] = []
    for descriptor in descriptors.iterdir():
        try:
            target = os.readlink(descriptor)
        except OSError:
            continue
        if target.startswith(str(directory)):
            opened.append(target)
    return opened


def test_cancel_stops_a_real_fragmented_download_and_closes_its_files(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fragment_server: str
) -> None:
    """Windows cannot delete an open file, so this also guards the cleanup there."""
    monkeypatch.setattr(yt_dlp_adapter, "find_ffmpeg", lambda: None)
    output_dir = tmp_path.resolve() / "out"
    cancel = Event()
    updates: list[DownloadProgress] = []
    seen: set[str] = set()

    def stop_midway(update: DownloadProgress) -> None:
        updates.append(update)
        if (update.downloaded_bytes or 0) > 2 * len(FRAGMENT):
            seen.update(names(output_dir))
            cancel.set()

    downloader = YtDlpVideoDownloader(lambda options: LocalFragmentEngine(options, fragment_server))

    with pytest.raises(DownloadCancelled):
        downloader.download(DownloadRequest(URL, output_dir=output_dir), stop_midway, cancel)

    assert any(name.endswith(".part") for name in seen), seen
    assert names(output_dir) == set()
    assert open_files_below(output_dir) == []
    assert (updates[-1].downloaded_bytes or 0) < FRAGMENTS * len(FRAGMENT)


class FailingEngine(InterruptedEngine):
    """Writes partial files, then fails without anybody asking to stop."""

    def download(self, url_list: list[str]) -> int:
        for name in (*PARTIAL_NAMES, *self.foreign):
            (self.output_dir / name).write_bytes(b"data")
        if self.error is not None:
            raise self.error
        return 1


def failing_downloader(
    output_dir: Path, error: Exception | None, foreign: tuple[str, ...] = ()
) -> YtDlpVideoDownloader:
    return YtDlpVideoDownloader(
        lambda options: FailingEngine(
            options, output_dir, Event(), "progress_hooks", error, [], foreign
        )
    )


@pytest.mark.parametrize(
    ("error", "raised", "message"),
    [
        (DownloadError("HTTP Error 403"), DownloadFailed, "HTTP 403"),
        (DownloadError("connection reset"), DownloadFailed, "The media download failed"),
        (OSError("No space left on device"), OutputDirectoryError, "No space left"),
        (KeyError("ogg"), KeyError, "ogg"),
        (None, DownloadFailed, "non-zero status"),
    ],
)
def test_a_failed_download_removes_its_files_and_keeps_the_reason(
    tmp_path: Path, error: Exception | None, raised: type[Exception], message: str
) -> None:
    for name in OTHER_NAMES:
        (tmp_path / name).write_bytes(b"keep")
    downloader = failing_downloader(tmp_path, error, foreign=FOREIGN_NAMES)

    with pytest.raises(raised, match=message):
        downloader.download(DownloadRequest(URL, output_dir=tmp_path))

    assert names(tmp_path) == {*OTHER_NAMES, *FOREIGN_NAMES}


@pytest.mark.parametrize(
    ("error", "raised", "reason"),
    [
        (DownloadError("HTTP Error 403"), DownloadFailed, "HTTP 403"),
        (OSError("No space left on device"), OutputDirectoryError, "No space left"),
    ],
)
def test_a_cleanup_failure_does_not_hide_why_the_download_failed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
    raised: type[DubilantError],
    reason: str,
) -> None:
    def refuse(path: Path, missing_ok: bool = False) -> None:
        raise PermissionError(f"{path.name} is in use")

    monkeypatch.setattr(Path, "unlink", refuse)
    downloader = failing_downloader(tmp_path, error)

    with pytest.raises(raised, match=f"{reason}.*could not be removed.*sample.mp4.part"):
        downloader.download(DownloadRequest(URL, output_dir=tmp_path))


def test_a_cleanup_failure_after_an_unexpected_error_is_added_as_a_note(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(path: Path, missing_ok: bool = False) -> None:
        raise PermissionError(f"{path.name} is in use")

    monkeypatch.setattr(Path, "unlink", refuse)
    downloader = failing_downloader(tmp_path, KeyError("ogg"))

    with pytest.raises(KeyError) as failure:
        downloader.download(DownloadRequest(URL, output_dir=tmp_path))

    assert "sample.mp4.part" in "".join(failure.value.__notes__)


class FinishingEngine(InterruptedEngine):
    """Reports a finished transfer (or none) after writing the given files."""

    written: tuple[str, ...] = ()
    reports = True

    def download(self, url_list: list[str]) -> int:
        for name in (*self.written, *self.foreign):
            (self.output_dir / name).write_bytes(b"data")
        hooks = self.params.get("progress_hooks")
        assert isinstance(hooks, list)
        if self.reports:
            for hook in hooks:
                hook({"status": "finished"})
        return 0


def finishing_downloader(
    output_dir: Path,
    written: tuple[str, ...],
    foreign: tuple[str, ...] = (),
    reports: bool = True,
) -> YtDlpVideoDownloader:
    def factory(options: dict[str, object]) -> FinishingEngine:
        engine = FinishingEngine(options, output_dir, Event(), "progress_hooks", None, [], foreign)
        engine.written = written
        engine.reports = reports
        return engine

    return YtDlpVideoDownloader(factory)


def test_another_programs_file_does_not_turn_a_finished_download_into_a_failure(
    tmp_path: Path,
) -> None:
    downloader = finishing_downloader(tmp_path, ("sample.mp4",), foreign=FOREIGN_NAMES)

    result = downloader.download(DownloadRequest(URL, output_dir=tmp_path))

    assert result.path == tmp_path.resolve() / "sample.mp4"
    assert names(tmp_path) == {"sample.mp4", *FOREIGN_NAMES}


@pytest.mark.parametrize(
    ("audio_format", "written"),
    [
        ("aac", "sample.m4a"),
        ("alac", "sample.m4a"),
        ("vorbis", "sample.ogg"),
        ("best", "sample.opus"),
    ],
)
def test_audio_formats_with_another_extension_are_not_failures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, audio_format: str, written: str
) -> None:
    """Otherwise the cleanup of a failed download would delete a good file."""
    monkeypatch.setattr(yt_dlp_adapter, "find_ffmpeg", lambda: Path("ffmpeg"))
    downloader = finishing_downloader(tmp_path, (written,))

    result = downloader.download(
        DownloadRequest(URL, output_dir=tmp_path, audio_only=True, audio_format=audio_format)
    )

    assert result.path.name == written
    assert names(tmp_path) == {written}


def test_a_file_the_engine_skipped_as_existing_is_never_removed(tmp_path: Path) -> None:
    """It appeared between the check and the download: this download did not create it."""
    downloader = finishing_downloader(tmp_path, ("sample.mp4",), reports=False)

    with pytest.raises(OutputAlreadyExists):
        downloader.download(DownloadRequest(URL, output_dir=tmp_path))

    assert names(tmp_path) == {"sample.mp4"}


class BreakingHandler(FragmentHandler):
    """Serves the media, but breaks one part while the server says so."""

    def do_GET(self) -> None:
        server = self.server
        assert isinstance(server, BreakingServer)
        server.requested.append(self.path)
        if self.path == "/part1":
            (server.output_dir / "sample.pt.srt").write_bytes(b"theirs")
        if self.path != server.broken_path or server.failures_left == 0:
            super().do_GET()
            return
        server.failures_left -= 1
        if server.mode == "missing":
            self.send_error(404)
        elif server.mode == "silent":
            server.release.wait(10)
        else:  # "truncated": half of what was promised, then the connection closes.
            self.send_response(200)
            self.send_header("Content-Length", str(len(FRAGMENT)))
            self.end_headers()
            self.wfile.write(FRAGMENT[: len(FRAGMENT) // 2])
            self.close_connection = True


class BreakingServer(ThreadingHTTPServer):
    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), BreakingHandler)
        self.requested: list[str] = []
        self.broken_path = ""
        self.mode = "missing"
        self.failures_left = -1  # For good, until a test says otherwise.
        self.output_dir = Path()
        self.release = Event()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}/"


@pytest.fixture
def breaking_server() -> Iterator[BreakingServer]:
    server = BreakingServer()
    Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.release.set()
    server.shutdown()
    server.server_close()


class LocalFileEngine(LocalFragmentEngine):
    """yt-dlp's real HTTP downloader, for a media file that is not split in parts."""

    def __init__(self, options: dict[str, object], base_url: str) -> None:
        super().__init__(options, base_url)
        self._info["formats"] = [
            {
                "format_id": "http",
                "ext": "mp4",
                "protocol": "http",
                "url": f"{base_url}file",
                "vcodec": "avc1",
                "acodec": "mp4a",
            }
        ]


def real_downloader(
    server: BreakingServer, engine: type[LocalFragmentEngine] = LocalFragmentEngine
) -> YtDlpVideoDownloader:
    return YtDlpVideoDownloader(
        lambda options: engine({**options, "socket_timeout": 0.5}, server.url)
    )


@pytest.mark.parametrize(
    ("engine", "broken_path", "mode"),
    [
        (LocalFragmentEngine, "/part0", "missing"),  # Fails before any progress is reported.
        (LocalFragmentEngine, "/part2", "missing"),  # yt-dlp would skip it and "finish".
        (LocalFragmentEngine, "/part2", "truncated"),
        (LocalFragmentEngine, "/part2", "silent"),
        (LocalFileEngine, "/file", "truncated"),
    ],
)
def test_a_part_that_stops_arriving_fails_cleans_up_and_can_be_tried_again(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    breaking_server: BreakingServer,
    engine: type[LocalFragmentEngine],
    broken_path: str,
    mode: str,
) -> None:
    monkeypatch.setattr(yt_dlp_adapter, "find_ffmpeg", lambda: None)
    output_dir = tmp_path.resolve() / "out"
    breaking_server.output_dir = output_dir
    breaking_server.broken_path = broken_path
    breaking_server.mode = mode
    downloader = real_downloader(breaking_server, engine)
    request = DownloadRequest(URL, output_dir=output_dir)
    open_while_removing: list[str] = []
    unlink = Path.unlink

    def checked_unlink(path: Path, missing_ok: bool = False) -> None:
        if path.parent == output_dir:  # Windows cannot delete an open file.
            open_while_removing.extend(open_files_below(output_dir))
        unlink(path, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", checked_unlink)

    with pytest.raises(DownloadFailed):
        downloader.download(request)

    theirs = {"sample.pt.srt"} if "/part1" in breaking_server.requested else set()
    assert names(output_dir) == theirs
    assert open_while_removing == []

    for name in theirs:
        (output_dir / name).unlink()
    breaking_server.broken_path = ""
    result = downloader.download(request)

    expected_parts = FRAGMENTS if engine is LocalFragmentEngine else 1
    assert result.path.stat().st_size == expected_parts * len(FRAGMENT)


@pytest.mark.parametrize("mode", ["missing", "truncated", "silent"])
def test_a_short_network_problem_is_retried_and_nothing_is_missing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    breaking_server: BreakingServer,
    mode: str,
) -> None:
    monkeypatch.setattr(yt_dlp_adapter, "find_ffmpeg", lambda: None)
    output_dir = tmp_path.resolve() / "out"
    breaking_server.output_dir = output_dir
    breaking_server.broken_path = "/part2"
    breaking_server.mode = mode
    breaking_server.failures_left = 2

    result = real_downloader(breaking_server).download(DownloadRequest(URL, output_dir=output_dir))

    assert result.path.stat().st_size == FRAGMENTS * len(FRAGMENT)


def test_a_title_in_other_alphabets_downloads_with_a_simplified_name(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, breaking_server: BreakingServer
) -> None:
    """The names are kept to plain characters (restrictfilenames), on every system."""
    monkeypatch.setattr(yt_dlp_adapter, "find_ffmpeg", lambda: None)
    output_dir = tmp_path.resolve() / "out"
    output_dir.mkdir()
    breaking_server.output_dir = output_dir

    class OtherAlphabets(LocalFileEngine):
        def __init__(self, options: dict[str, object], base_url: str) -> None:
            super().__init__(options, base_url)
            self._info["title"] = "日本語 中文 한국어 🎉 Ação Привет title"

    result = real_downloader(breaking_server, OtherAlphabets).download(
        DownloadRequest(URL, output_dir=output_dir)
    )

    assert result.path.name == "Acao_title [abc123].mp4"
    assert result.path.stat().st_size == len(FRAGMENT)
