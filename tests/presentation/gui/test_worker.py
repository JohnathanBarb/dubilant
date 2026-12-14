from threading import Event
from time import monotonic, sleep

from dubilant.application.ports import CancelSignal, ProgressCallback
from dubilant.domain.errors import DownloadFailed
from dubilant.domain.models import DownloadProgress
from dubilant.presentation.gui.worker import Failed, Progressed, Succeeded, Worker, WorkerEvent

TIMEOUT = 5.0


def read_until_idle(worker: Worker[str]) -> list[WorkerEvent[str]]:
    events: list[WorkerEvent[str]] = []
    deadline = monotonic() + TIMEOUT
    while worker.busy:
        assert monotonic() < deadline, "the operation did not end"
        events.extend(worker.read())
        sleep(0.005)
    return events


def test_events_arrive_in_order() -> None:
    worker: Worker[str] = Worker()
    first_read = Event()

    def operation(progress: ProgressCallback, cancel: CancelSignal) -> str:
        progress(DownloadProgress(percentage=10))
        assert first_read.wait(TIMEOUT)
        progress(DownloadProgress(percentage=20))
        return "done"

    assert worker.start(operation)
    events: list[WorkerEvent[str]] = []
    deadline = monotonic() + TIMEOUT
    while not events:
        assert monotonic() < deadline
        events = worker.read()
    first_read.set()
    events.extend(read_until_idle(worker))

    assert events == [
        Progressed(DownloadProgress(percentage=10)),
        Progressed(DownloadProgress(percentage=20)),
        Succeeded("done"),
    ]


def test_progress_within_one_read_is_collapsed_to_the_latest() -> None:
    worker: Worker[str] = Worker()
    queued = Event()

    def operation(progress: ProgressCallback, cancel: CancelSignal) -> str:
        for percentage in (1, 2, 3):
            progress(DownloadProgress(percentage=percentage))
        queued.set()
        cancel_requested.wait(TIMEOUT)
        return "done"

    cancel_requested = Event()
    worker.start(operation)
    assert queued.wait(TIMEOUT)

    assert worker.read() == [Progressed(DownloadProgress(percentage=3))]
    cancel_requested.set()
    assert read_until_idle(worker) == [Succeeded("done")]


def test_a_second_operation_is_refused_while_one_runs() -> None:
    worker: Worker[str] = Worker()
    release = Event()
    started: list[str] = []

    def operation(progress: ProgressCallback, cancel: CancelSignal) -> str:
        release.wait(TIMEOUT)
        return "first"

    def second(progress: ProgressCallback, cancel: CancelSignal) -> str:
        started.append("second")
        return "second"

    assert worker.start(operation)
    assert not worker.start(second)
    release.set()
    assert read_until_idle(worker) == [Succeeded("first")]
    assert started == []
    assert worker.start(second)
    assert read_until_idle(worker) == [Succeeded("second")]


def test_exceptions_become_error_events() -> None:
    for error in (DownloadFailed("no"), RuntimeError("boom")):
        worker: Worker[str] = Worker()

        def operation(
            progress: ProgressCallback, cancel: CancelSignal, raised: Exception = error
        ) -> str:
            raise raised

        worker.start(operation)

        assert read_until_idle(worker) == [Failed(error)]


def test_cancel_reaches_the_operation() -> None:
    worker: Worker[str] = Worker()
    running = Event()

    def operation(progress: ProgressCallback, cancel: CancelSignal) -> str:
        running.set()
        deadline = monotonic() + TIMEOUT
        while not cancel.is_set() and monotonic() < deadline:
            sleep(0.005)
        return "stopped" if cancel.is_set() else "ran to the end"

    worker.start(operation)
    assert running.wait(TIMEOUT)
    worker.request_cancel()

    assert read_until_idle(worker) == [Succeeded("stopped")]


def test_an_abandoned_operation_is_discarded_and_does_not_block_the_next() -> None:
    worker: Worker[str] = Worker()
    release = Event()
    finished = Event()

    def slow(progress: ProgressCallback, cancel: CancelSignal) -> str:
        release.wait(TIMEOUT)
        progress(DownloadProgress(percentage=50))
        finished.set()
        return "late"

    worker.start(slow)
    worker.abandon()

    assert not worker.busy
    assert worker.start(lambda progress, cancel: "next")
    release.set()
    assert finished.wait(TIMEOUT)
    assert read_until_idle(worker) == [Succeeded("next")]
    assert worker.read() == []
