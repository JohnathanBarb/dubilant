"""Run one use case at a time on a background thread and queue what happens.

The window reads the queue from the Tk thread; nothing here imports tkinter. Every method
is meant for that one thread, and the background threads only put events on the queue.
"""

from collections.abc import Callable
from dataclasses import dataclass
from queue import Empty, Queue
from threading import Event, Thread

from dubilant.application.ports import CancelSignal, ProgressCallback
from dubilant.domain.models import DownloadProgress


@dataclass(frozen=True, slots=True)
class Progressed:
    """The running download moved on."""

    progress: DownloadProgress


@dataclass(frozen=True, slots=True)
class Succeeded[Result]:
    """The operation ended and returned a value."""

    value: Result


@dataclass(frozen=True, slots=True)
class Failed:
    """The operation ended with an exception, expected or not."""

    error: Exception


type WorkerEvent[Result] = Progressed | Succeeded[Result] | Failed
type Operation[Result] = Callable[[ProgressCallback, CancelSignal], Result]


class Worker[Result]:
    """At most one operation is active; an abandoned one is ignored from then on."""

    def __init__(self) -> None:
        self._events: Queue[tuple[int, WorkerEvent[Result]]] = Queue()
        self._started = 0
        self._active: int | None = None
        self._cancel = Event()

    @property
    def busy(self) -> bool:
        return self._active is not None

    def start(self, operation: Operation[Result]) -> bool:
        """Start the operation, or return False because one is already active."""
        if self.busy:
            return False
        self._started += 1
        self._active = self._started
        self._cancel = Event()
        # A daemon thread never keeps the program alive after the window has closed.
        Thread(target=self._run, args=(self._started, operation, self._cancel), daemon=True).start()
        return True

    def request_cancel(self) -> None:
        """Ask the active operation to stop; it stays active until it reports back."""
        self._cancel.set()

    def abandon(self) -> None:
        """Stop waiting for the active operation and discard whatever it still sends."""
        self._cancel.set()
        self._active = None

    def read(self) -> list[WorkerEvent[Result]]:
        """Take the queued events of the active operation, keeping only the newest progress."""
        progress: Progressed | None = None
        ending: Succeeded[Result] | Failed | None = None
        while ending is None:
            try:
                number, event = self._events.get_nowait()
            except Empty:
                break
            if number != self._active:
                continue
            if isinstance(event, Progressed):
                progress = event
            else:
                ending = event
                self._active = None
        events: list[WorkerEvent[Result]] = [] if progress is None else [progress]
        if ending is not None:
            events.append(ending)
        return events

    def _run(self, number: int, operation: Operation[Result], cancel: CancelSignal) -> None:
        def report(progress: DownloadProgress) -> None:
            self._events.put((number, Progressed(progress)))

        try:
            value = operation(report, cancel)
        except Exception as error:  # Shown in the window (F004 FR-007), never dropped.
            self._events.put((number, Failed(error)))
        else:
            self._events.put((number, Succeeded(value)))
