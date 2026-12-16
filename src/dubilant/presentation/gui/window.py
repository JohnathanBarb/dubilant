"""The window's widgets and flows. Everything here runs on the Tk thread.

Use cases run on the worker's thread; this module reads its queue every POLL_MS and never
touches a widget from anywhere else. It holds no rule the domain already holds.
"""

import tkinter as tk
from collections.abc import Callable
from enum import StrEnum
from functools import partial
from pathlib import Path
from time import monotonic
from tkinter import filedialog, messagebox, ttk
from typing import Protocol

from dubilant.application.browser_cookies import BrowserAvailability, make_browser_cookies_config
from dubilant.application.ports import CancelSignal, ProgressCallback
from dubilant.domain.errors import DownloadCancelled, OutputDirectoryError
from dubilant.domain.models import (
    QUALITY_CHOICES,
    DownloadProgress,
    DownloadRequest,
    DownloadResult,
    MediaInfo,
)
from dubilant.presentation.bootstrap import Services
from dubilant.presentation.formatting import safe_terminal_text
from dubilant.presentation.gui import texts
from dubilant.presentation.gui.fonts import use_readable_fonts
from dubilant.presentation.gui.worker import Failed, Progressed, Succeeded, Worker, WorkerEvent

POLL_MS = 100
# How long a closed window's process may take to cancel and clean up before it exits.
CLOSE_TIMEOUT_SECONDS = 60.0
MINIMUM_SIZE = (760, 560)

MAC_QUIT_COMMAND = "::tk::mac::Quit"

type ServicesFactory = Callable[..., Services]
type Outcome = MediaInfo | DownloadResult | tuple[BrowserAvailability, ...]


def _is_aqua(root: tk.Tk) -> bool:
    """The native macOS interface of Tk (Tk's name for it is "aqua")."""
    return str(root.tk.call("tk", "windowingsystem")) == "aqua"


class Operation(StrEnum):
    BROWSERS = "browsers"
    INSPECT = "inspect"
    DOWNLOAD = "download"


class Dialogs(Protocol):
    """The system dialogs, replaceable in tests."""

    def confirm(self, title: str, question: str) -> bool: ...

    def choose_folder(self, initial: str) -> str | None: ...

    def inform(self, title: str, text: str) -> None: ...


class TkDialogs:
    def __init__(self, parent: tk.Tk) -> None:
        self._parent = parent
        _translate_dialogs(parent)

    def confirm(self, title: str, question: str) -> bool:
        return messagebox.askyesno(title, question, parent=self._parent)

    def choose_folder(self, initial: str) -> str | None:
        chosen = filedialog.askdirectory(
            title=texts.CHOOSE_FOLDER_TITLE,
            initialdir=initial,
            mustexist=True,
            parent=self._parent,
        )
        # Tk answers a cancelled picker with an empty string or an empty tuple.
        return chosen if isinstance(chosen, str) and chosen else None

    def inform(self, title: str, text: str) -> None:
        messagebox.showinfo(title, text, parent=self._parent)


def _translate_dialogs(root: tk.Tk) -> None:
    """Put Tk's own dialogs in Portuguese; Windows draws native ones and ignores this."""
    root.tk.call("package", "require", "msgcat")
    root.tk.call("::msgcat::mclocale", "pt_br")
    for source, translation in texts.DIALOG_TRANSLATIONS.items():
        # Tk looks its messages up in its own namespace.
        command = ("::msgcat::mcset", "pt_br", source, translation)
        root.tk.call("namespace", "eval", "::tk", command)


class MainWindow:
    """The single window of 'dubilant gui'."""

    def __init__(
        self,
        root: tk.Tk,
        services_factory: ServicesFactory,
        default_folder: Path,
        dialogs: Dialogs | None = None,
    ) -> None:
        self.root = root
        self._services_factory = services_factory
        self._dialogs: Dialogs = dialogs if dialogs is not None else TkDialogs(root)
        self._worker: Worker[Outcome] = Worker()
        self._operation: Operation | None = None
        self._cancel_requested = False
        self._finalizing = False
        self._audio_download = False
        self._closing_deadline: float | None = None
        self._browser_identifiers: list[str | None] = [None]
        self.error_dialog: tk.Toplevel | None = None
        self.error_message = ""
        self.error_details = ""

        self.url_var = tk.StringVar(master=root)
        self.mode_var = tk.StringVar(master=root, value="video")
        self.quality_var = tk.StringVar(master=root, value=texts.BEST_QUALITY)
        self.audio_var = tk.StringVar(master=root, value=texts.AUDIO_FORMATS[0])
        self.folder_var = tk.StringVar(master=root, value=str(default_folder))
        self.status_var = tk.StringVar(master=root, value=texts.STATUS_READY)
        self.progress_var = tk.StringVar(master=root)
        self.path_var = tk.StringVar(master=root)
        self.info_vars = tuple(tk.StringVar(master=root) for _ in range(5))

        root.title(texts.WINDOW_TITLE)
        # Before any widget: they take their sizes from the fonts.
        self._scale = use_readable_fonts(root)
        width, height = (self._pixels(size) for size in MINIMUM_SIZE)
        root.minsize(min(width, root.winfo_screenwidth()), min(height, root.winfo_screenheight()))
        root.protocol("WM_DELETE_WINDOW", self.close)
        self._aqua = _is_aqua(root)
        if self._aqua:
            # Cmd+Q, the application menu and the Dock would otherwise make Tk exit at once,
            # without the question about a running download and without the cleanup.
            root.createcommand(MAC_QUIT_COMMAND, self.close)
        self._build()
        self._show_busy(False)
        self._poll_id = root.after(POLL_MS, self._poll)
        self._start(Operation.BROWSERS, self._list_browsers, texts.STATUS_LOADING)

    @property
    def busy(self) -> bool:
        return self._worker.busy

    def _pixels(self, size: int) -> int:
        """A size given for a desktop at 100 %, at this desktop's scale."""
        return round(size * self._scale)

    def _build(self) -> None:
        frame = ttk.Frame(self.root, padding=10)
        frame.grid(row=0, column=0, sticky="nsew")
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(1, weight=1)

        source = ttk.Frame(frame)
        source.grid(row=0, column=0, sticky="ew")
        # The spare width goes after the browser list; the link field spans it as well.
        source.columnconfigure(2, weight=1)
        ttk.Label(source, text=texts.LINK).grid(row=0, column=0, sticky="w", padx=(0, 8))
        self.url_entry = ttk.Entry(source, textvariable=self.url_var)
        self.url_entry.grid(row=0, column=1, columnspan=2, sticky="ew")
        self.url_entry.bind("<Return>", lambda event: self.inspect())
        self.url_entry.bind("<Button-3>", self._open_link_menu)
        if self._aqua:
            # A Mac's one-button mouse: Control-click is the secondary click. Tk on the Mac may
            # already turn it into Button-3 (a hypothesis, not seen on a real Mac); if so this
            # bind is redundant. It stays until someone checks on a real Mac.
            self.url_entry.bind("<Control-Button-1>", self._open_link_menu_on_control_click)
        self.url_entry.focus_set()
        self.link_menu = tk.Menu(self.root, tearoff=False)
        for label, action in (
            (texts.CUT, "<<Cut>>"),
            (texts.COPY, "<<Copy>>"),
            (texts.PASTE, "<<Paste>>"),
        ):
            self.link_menu.add_command(
                label=label, command=partial(self.url_entry.event_generate, action)
            )
        self.details_button = ttk.Button(source, text=texts.DETAILS_BUTTON, command=self.inspect)
        self.details_button.grid(row=0, column=3, padx=(8, 0))
        ttk.Label(source, text=texts.BROWSER).grid(row=1, column=0, sticky="w", padx=(0, 8))
        self.browser_box = ttk.Combobox(
            source, state="readonly", width=28, values=[texts.NO_BROWSER]
        )
        self.browser_box.current(0)
        self.browser_box.grid(row=1, column=1, sticky="w", pady=(6, 0))
        ttk.Button(source, text=texts.BROWSER_HELP_BUTTON, width=4, command=self.show_help).grid(
            row=1, column=2, sticky="w", pady=(6, 0)
        )

        media = ttk.Frame(frame)
        media.grid(row=1, column=0, sticky="nsew", pady=10)
        media.columnconfigure(0, weight=1)
        media.rowconfigure(1, weight=1)
        details = ttk.Frame(media)
        details.grid(row=0, column=0, columnspan=2, sticky="ew")
        details.columnconfigure(1, weight=1)
        labels = (texts.TITLE, texts.PLATFORM, texts.DURATION, texts.AUTHOR, texts.AVAILABILITY)
        positions = ((0, 0, 5), (1, 0, 1), (1, 2, 1), (2, 0, 1), (2, 2, 1))
        for label, variable, (row, column, span) in zip(
            labels, self.info_vars, positions, strict=True
        ):
            ttk.Label(details, text=f"{label}:").grid(row=row, column=column, sticky="nw")
            wrap = self._pixels(620 if span > 1 else 260)
            ttk.Label(details, textvariable=variable, wraplength=wrap).grid(
                row=row, column=column + 1, columnspan=span, sticky="w", padx=(4, 16)
            )
        self.format_table = ttk.Treeview(
            media,
            columns=[str(index) for index in range(len(texts.FORMAT_COLUMNS))],
            show="headings",
            height=6,
        )
        for index, heading in enumerate(texts.FORMAT_COLUMNS):
            self.format_table.heading(str(index), text=heading)
            self.format_table.column(str(index), width=self._pixels(110), stretch=True)
        self.format_table.grid(row=1, column=0, sticky="nsew", pady=(6, 0))
        scrollbar = ttk.Scrollbar(media, orient="vertical", command=self.format_table.yview)
        scrollbar.grid(row=1, column=1, sticky="ns", pady=(6, 0))
        self.format_table.configure(yscrollcommand=scrollbar.set)

        options = ttk.Frame(frame)
        options.grid(row=2, column=0, sticky="ew")
        options.columnconfigure(3, weight=1)
        ttk.Radiobutton(
            options,
            text=texts.VIDEO_MODE,
            value="video",
            variable=self.mode_var,
            command=self._apply_mode,
        ).grid(row=0, column=0, sticky="w")
        ttk.Label(options, text=texts.QUALITY).grid(row=0, column=1, sticky="w", padx=8)
        ttk.Combobox(
            options,
            state="readonly",
            textvariable=self.quality_var,
            values=[texts.BEST_QUALITY, *QUALITY_CHOICES[1:]],
        ).grid(row=0, column=2, sticky="w")
        ttk.Radiobutton(
            options,
            text=texts.AUDIO_MODE,
            value="audio",
            variable=self.mode_var,
            command=self._apply_mode,
        ).grid(row=1, column=0, sticky="w", pady=(4, 0))
        ttk.Label(options, text=texts.AUDIO_FORMAT).grid(row=1, column=1, sticky="w", padx=8)
        # Read-only when enabled: another format would fail only after the whole download.
        self.audio_box = ttk.Combobox(
            options, textvariable=self.audio_var, values=list(texts.AUDIO_FORMATS)
        )
        self.audio_box.grid(row=1, column=2, sticky="w", pady=(4, 0))
        ttk.Label(options, text=texts.FOLDER).grid(row=2, column=0, sticky="w", pady=(6, 0))
        ttk.Entry(options, textvariable=self.folder_var).grid(
            row=2, column=1, columnspan=3, sticky="ew", padx=(8, 0), pady=(6, 0)
        )
        ttk.Button(options, text=texts.CHOOSE_FOLDER, command=self.choose_folder).grid(
            row=2, column=4, padx=(8, 0), pady=(6, 0)
        )
        self._apply_mode()

        actions = ttk.Frame(frame)
        actions.grid(row=3, column=0, sticky="e", pady=8)
        self.download_button = ttk.Button(
            actions, text=texts.DOWNLOAD_BUTTON, command=self.download
        )
        self.download_button.grid(row=0, column=0)
        self.cancel_button = ttk.Button(actions, text=texts.CANCEL_BUTTON, command=self.cancel)
        self.cancel_button.grid(row=0, column=1, padx=(8, 0))

        self.progress_bar = ttk.Progressbar(frame, maximum=100)
        self.progress_bar.grid(row=4, column=0, sticky="ew")
        ttk.Label(frame, textvariable=self.progress_var).grid(row=5, column=0, sticky="w")
        ttk.Label(frame, textvariable=self.status_var, wraplength=self._pixels(720)).grid(
            row=6, column=0, sticky="w"
        )
        result = ttk.Frame(frame)
        result.grid(row=7, column=0, sticky="ew", pady=(4, 0))
        result.columnconfigure(1, weight=1)
        ttk.Label(result, text=texts.FILE).grid(row=0, column=0, padx=(0, 8))
        # Read-only, so the path can be selected and copied but not edited.
        ttk.Entry(result, textvariable=self.path_var, state="readonly").grid(
            row=0, column=1, sticky="ew"
        )

    def _apply_mode(self) -> None:
        audio = self.mode_var.get() == "audio"
        self.audio_box.configure(state="readonly" if audio else "disabled")

    def _open_link_menu(self, event: "tk.Event[ttk.Entry]") -> None:
        self.url_entry.focus_set()
        self.link_menu.tk_popup(event.x_root, event.y_root)

    def _open_link_menu_on_control_click(self, event: "tk.Event[ttk.Entry]") -> str:
        self._open_link_menu(event)
        # The field's own click handling would move the cursor and clear the selection.
        return "break"

    def show_help(self) -> None:
        self._dialogs.inform(texts.BROWSER, texts.BROWSER_HELP)

    def choose_folder(self) -> None:
        chosen = self._dialogs.choose_folder(self.folder_var.get())
        if chosen is not None:
            self.folder_var.set(str(Path(chosen)))

    def _selected_browser(self) -> str | None:
        index = self.browser_box.current()
        return self._browser_identifiers[index] if index >= 0 else None

    def _services(self, browser: str | None) -> Services:
        """Build services for one operation, with the cookie choice made for it."""
        cookies = make_browser_cookies_config(browser) if browser is not None else None
        return self._services_factory(cookies)

    def _list_browsers(self, progress: ProgressCallback, cancel: CancelSignal) -> Outcome:
        return self._services(None).list_browsers.execute()

    def inspect(self) -> None:
        if self.busy:
            return
        url = self.url_var.get().strip()
        browser = self._selected_browser()

        def operation(progress: ProgressCallback, cancel: CancelSignal) -> Outcome:
            return self._services(browser).inspect_media.execute(url)

        self._clear_media()
        self._start(Operation.INSPECT, operation, texts.STATUS_INSPECTING)

    def download(self) -> None:
        if self.busy:
            return
        url = self.url_var.get().strip()
        browser = self._selected_browser()
        folder = self.folder_var.get().strip()
        quality = self.quality_var.get()
        if quality == texts.BEST_QUALITY:
            quality = QUALITY_CHOICES[0]
        audio_only = self.mode_var.get() == "audio"
        audio_format = self.audio_var.get().strip()

        def operation(progress: ProgressCallback, cancel: CancelSignal) -> Outcome:
            # An empty field would mean the current directory, which nobody chose.
            if not folder:
                raise OutputDirectoryError("No output folder was chosen.")
            request = DownloadRequest(
                url=url,
                output_dir=Path(folder),
                quality=quality,
                audio_only=audio_only,
                audio_format=audio_format,
            )
            return self._services(browser).download_video.execute(request, progress, cancel)

        self._audio_download = audio_only
        self._start(Operation.DOWNLOAD, operation, texts.STATUS_DOWNLOADING)

    def cancel(self) -> None:
        if not self.busy:
            return
        if self._operation is Operation.DOWNLOAD:
            self._request_download_cancel()
            return
        # Nothing was written: stop waiting and discard the late answer.
        self._worker.abandon()
        status = (
            texts.STATUS_INSPECTION_CANCELLED
            if self._operation is Operation.INSPECT
            else texts.STATUS_READY
        )
        self._finish()
        self.status_var.set(status)

    def _request_download_cancel(self) -> None:
        self._cancel_requested = True
        self._worker.request_cancel()
        self._show_cancelling()

    def _show_cancelling(self) -> None:
        self.status_var.set(
            texts.STATUS_CANCELLING_AFTER_FFMPEG if self._finalizing else texts.STATUS_CANCELLING
        )

    def close(self) -> None:
        if self._closing_deadline is not None:
            return
        if self.busy and self._operation is Operation.DOWNLOAD:
            if not self._dialogs.confirm(texts.QUIT_TITLE, texts.QUIT_QUESTION):
                return
            # The download may have ended while the question was on screen.
            if self.busy:
                # The window goes away now; the process stays until the files are cleaned up.
                self._closing_deadline = monotonic() + CLOSE_TIMEOUT_SECONDS
                self._dismiss_error()
                self.root.withdraw()
                self._request_download_cancel()
                return
        self.destroy()

    def destroy(self) -> None:
        self._worker.abandon()
        self.root.after_cancel(self._poll_id)
        self.root.destroy()

    def _start(
        self,
        kind: Operation,
        operation: Callable[[ProgressCallback, CancelSignal], Outcome],
        status: str,
    ) -> None:
        self._operation = kind
        self._cancel_requested = False
        self._finalizing = False
        self._dismiss_error()
        self.progress_var.set("")
        self.path_var.set("")
        self.status_var.set(status)
        self._show_busy(True)
        self._animate_progress()
        self._worker.start(operation)

    def _show_busy(self, busy: bool) -> None:
        for button in (self.details_button, self.download_button):
            button.state(["disabled" if busy else "!disabled"])
        self.cancel_button.state(["!disabled" if busy else "disabled"])

    def _animate_progress(self) -> None:
        self.progress_bar.stop()
        self.progress_bar.configure(mode="indeterminate", value=0)
        self.progress_bar.start()

    def _set_progress(self, value: float) -> None:
        self.progress_bar.stop()
        self.progress_bar.configure(mode="determinate", value=value)

    def _finish(self) -> None:
        self._set_progress(0)
        self._show_busy(False)

    def _poll(self) -> None:
        for event in self._worker.read():
            self._handle(event)
        if self._closing_deadline is not None:
            if not self.busy or monotonic() >= self._closing_deadline:
                self.destroy()
                return
        self._poll_id = self.root.after(POLL_MS, self._poll)

    def _handle(self, event: WorkerEvent[Outcome]) -> None:
        match event:
            case Progressed(progress=progress):
                self._show_progress(progress)
            case Succeeded(value=value):
                self._finish()
                self._show_result(value)
            case Failed(error=error):
                self._finish()
                self._show_error(error)

    def _show_progress(self, progress: DownloadProgress) -> None:
        self.progress_var.set(texts.progress_text(progress))
        percentage = progress.percentage
        was_finalizing = self._finalizing
        # At 100 % the engine may still be merging or converting, without saying so.
        self._finalizing = percentage is not None and percentage >= 100
        if percentage is None or self._finalizing:
            if str(self.progress_bar.cget("mode")) != "indeterminate" or not was_finalizing:
                self._animate_progress()
        else:
            self._set_progress(percentage)
        if self._cancel_requested:
            self._show_cancelling()
        elif not self._finalizing:
            self.status_var.set(texts.STATUS_DOWNLOADING)
        elif self._audio_download:
            self.status_var.set(texts.STATUS_CONVERTING)
        else:
            self.status_var.set(texts.STATUS_MERGING)

    def _show_result(self, value: Outcome) -> None:
        match value:
            case DownloadResult(path=path):
                self._set_progress(100)
                self.path_var.set(safe_terminal_text(str(path)))
                self.status_var.set(texts.STATUS_DONE)
            case MediaInfo():
                for variable, text in zip(self.info_vars, texts.media_values(value), strict=True):
                    variable.set(text)
                for media_format in value.formats:
                    self.format_table.insert("", "end", values=texts.format_row(media_format))
                self.status_var.set(texts.STATUS_INSPECTED)
            case _:
                self._show_browsers(value)

    def _show_browsers(self, browsers: tuple[BrowserAvailability, ...]) -> None:
        self._browser_identifiers = [None, *(browser.identifier for browser in browsers)]
        self.browser_box.configure(
            values=[texts.NO_BROWSER, *(texts.browser_label(browser) for browser in browsers)]
        )
        # Never preselected: using a browser's login is always the user's own choice.
        self.browser_box.current(0)
        self.status_var.set(texts.STATUS_READY)

    def _clear_media(self) -> None:
        for variable in self.info_vars:
            variable.set("")
        self.format_table.delete(*self.format_table.get_children())

    def _show_error(self, error: Exception) -> None:
        message, details = texts.describe_error(error)
        self.status_var.set(f"Status: {message}")
        # The user asked for it, so the status line is enough and no percentage stays behind.
        if isinstance(error, DownloadCancelled):
            self.progress_var.set("")
            return
        # A closed window shows nothing more.
        if self._closing_deadline is not None:
            return
        self._dismiss_error()
        self.error_message = message
        self.error_details = details
        dialog = tk.Toplevel(self.root)
        self.error_dialog = dialog
        dialog.title(texts.ERROR_TITLE)
        dialog.transient(self.root)
        dialog.protocol("WM_DELETE_WINDOW", self._dismiss_error)
        body = ttk.Frame(dialog, padding=12)
        body.grid(row=0, column=0, sticky="nsew")
        ttk.Label(body, text=message, wraplength=self._pixels(420)).grid(
            row=0, column=0, columnspan=2, sticky="w"
        )
        original = tk.Text(body, width=60, height=6, wrap="word")
        original.insert("1.0", details)
        original.configure(state="disabled")

        def toggle_details() -> None:
            if original.winfo_manager():
                original.grid_remove()
            else:
                original.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(8, 0))

        ttk.Button(body, text=texts.ERROR_DETAILS, command=toggle_details).grid(
            row=1, column=0, sticky="w", pady=(12, 0)
        )
        close = ttk.Button(body, text=texts.CLOSE, command=self._dismiss_error)
        close.grid(row=1, column=1, sticky="e", pady=(12, 0))
        close.focus_set()

    def _dismiss_error(self) -> None:
        if self.error_dialog is not None:
            self.error_dialog.destroy()
            self.error_dialog = None
