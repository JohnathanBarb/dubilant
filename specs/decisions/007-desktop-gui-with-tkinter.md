# ADR 007 — Desktop Window Built with Tkinter, Shipped Inside the Existing Executable

**Status:** Accepted
**Date:** 2026-12-13
**Related:** F004 (`specs/features/004-graphical-interface.md`); ADR 002 (lightweight Clean Architecture), ADR 003 (Typer), ADR 004, ADR 005, ADR 006 (standalone executables)
**Supersedes:** nothing. If accepted, it requires the updates listed in "Required updates"; accepted ADRs are not rewritten.

## Context

The owner asked for a desktop window (not a web page, not a terminal UI) offering everything the CLI does: inspect, list formats, download video or audio only with quality, audio extension and output folder, a progress bar, optional browser cookies (F002) and browser detection. One intended user is a non-technical friend on Windows or Linux who runs the standalone executable (F003).

Constraints that shape the decision:

- The executable is a PyInstaller onefile that already carries FFmpeg and Deno: 149.7 MB on Linux, archives of 142 MB (Linux) and 130 MB (Windows) on CI, 346 MB unpacked to the temporary directory on every run, about 1.5 s to start (ADR 006).
- The Linux build must need glibc 2.35 at most (F003 FR-003).
- The presentation layer owns user interaction; it must not implement download logic (ARCHITECTURE §4.4, §13).
- `VideoDownloader.download` reports progress through a callback and cannot be cancelled.
- A Windows executable is either a console program (opens a terminal window when double-clicked) or a windowed program (has no standard output, so the CLI cannot print).

## Options

### Toolkit

Measured on Linux x86_64 (Fedora, glibc 2.44) with uv-managed CPython 3.14.10 and PyInstaller 6.22.3, building three minimal onefile programs (a baseline that prints and exits; a ttk window with entry, progress bar and table; a Qt window with the same widgets):

| | Baseline | Tkinter (ttk) | PySide6-Essentials 6.12.1 |
|---|---|---|---|
| Executable | 13.3 MB | 16.9 MB (+3.6 MB) | 73.0 MB (+59.7 MB) |
| Unpacked per run | 36.8 MB | 45.6 MB (+8.8 MB) | 190.1 MB (+153.3 MB) |
| Start to exit | 0.20 s | not measurable here (1) | 0.89 s, offscreen (+0.69 s) |
| Highest glibc needed by the toolkit files | n/a | 2.15 (Tcl/Tk 9.0 of the uv Python) | 2.34 (wheel tag `manylinux_2_34`) |
| Host libraries pulled in by PyInstaller | none | none (Tk has X11 linked in) | `libgtk-3`, `libglycin-2`, `libcrypto.so.4`, `libxcb-cursor`, `libX11-xcb` from the build machine |
| New dependency | none (standard library) | none | `pyside6-essentials` + `shiboken6` |
| License | PSF / Tcl-Tk BSD-style | same | LGPL v3 (or commercial) |
| Look | Native-like on Windows (`vista` theme); plain on Linux (`clam` theme) | same | Native-like on both; Wayland native; automatic HiDPI |
| Headless CI | Needs an X server on Linux (Xvfb); Windows runners have a desktop | same | `QT_QPA_PLATFORM=offscreen`, no X server |

(1) The sandbox used for the measurement has no display: the frozen Tk program loaded `_tkinter`, Tcl and Tk and stopped at `couldn't connect to display`, which shows the bundling works but gives no meaningful start time.

Other toolkits were not measured because each fails a stated constraint: wxPython publishes no manylinux wheels on PyPI; pywebview, Flet and Electron-style shells are web technology, which the owner declined; CustomTkinter adds a dependency for looks only (its last release dates from January 2024).

### Delivery

| | One console executable for both modes | Two full executables (console + windowed) | Console executable + small windowed launcher (Windows only) |
|---|---|---|---|
| Windows archive size | about +4 MB | about +130 MB (estimate: FFmpeg and Deno twice) | about +4 MB plus the launcher (estimate 7–10 MB, not measured) |
| Double-click on Windows 11 | A terminal window opens behind the window (2) | Clean | Clean |
| CLI from a terminal | Works | Works | Works |
| Moving parts | 1 build | 2 builds | 2 builds, the second tiny |

(2) PyInstaller's `--hide-console hide-early` hides the console only when Windows Console Host is the default terminal. On Windows 11 the default is Windows Terminal, where the window cannot be hidden ([PyInstaller #8022](https://github.com/pyinstaller/pyinstaller/issues/8022), [microsoft/terminal #12464](https://github.com/microsoft/terminal/issues/12464)). Closing that terminal window also kills the program.

A windowed-only executable that re-attaches to the parent console was rejected: the shell does not wait for it, output lands after the prompt and the exit code is lost, which breaks the CLI.

## Decision

1. **Toolkit: Tkinter with ttk widgets**, from the Python standard library. No new runtime, dev or build dependency.
2. **The window lives only in the presentation layer**, in `src/dubilant/presentation/gui/`. It calls the same use cases as the CLI through `build_services`, never imports yt-dlp or Typer, and Typer stays in `cli.py` (ADR 003).
3. **No frozen UI:** every use case runs on one background thread at a time; progress and results reach the Tk thread through a `queue.Queue` read every 100 ms with `after()`. Only the Tk thread touches widgets.
4. **Cooperative cancellation enters the port** as an optional argument of `VideoDownloader.download` and `DownloadVideo.execute`: `cancel: CancelSignal | None = None`, where `CancelSignal` is an application-owned `Protocol` with `is_set() -> bool` (a `threading.Event` satisfies it). The adapter checks it on every progress and post-processing event, stops the engine, removes the partial files of that download and raises a new domain error `DownloadCancelled`. The CLI passes nothing and behaves as before. Inspect and format listing are not cancellable; the window discards their late results.
5. **One application executable with both modes.** `dubilant gui` opens the window; the frozen executable started with no arguments opens the window too. On Windows the archive adds a small windowed launcher `dubilant-gui.exe` that starts `dubilant.exe gui` next to it with `CREATE_NO_WINDOW` and exits; `dubilant.exe` keeps its console and is built with `--hide-console hide-early` for Windows 10. Linux gets no launcher.
6. **Window language: Brazilian Portuguese only**, with fixed strings in one module and no translation framework. The CLI stays in English. Error messages are chosen by error class; the original English text appears under "Detalhes".

## Consequences

Positive:
- Smallest growth: about +4 MB per executable and +9 MB unpacked per run, against +60 MB and +153 MB for Qt.
- No new dependency, no new license obligation, no host library bundled, glibc margin unchanged.
- The CLI, its options and its tests are unchanged; the port change is additive.
- The friend double-clicks one file and gets a window, on Windows 11 too.

Negative:
- Tk looks plain on Linux and needs X11 or XWayland; a pure Wayland session without XWayland cannot show it.
- Tk is not thread-safe, so the queue-and-poll pattern is mandatory and must be reviewed.
- Widget tests need Xvfb on the Linux runner.
- On Windows, HiDPI rendering depends on the process being DPI-aware; it may need an explicit call at start-up (to verify).
- The Windows archive has two executables, which the README must explain.
- The Tk version depends on the Python build used by CI (9.0 in the uv-managed 3.14 measured here; 3.13 not checked).
- A Python install can lack Tk (Fedora's system Python needs `python3-tkinter`, measured); `dubilant gui` must say so clearly.
- Cancellation stops between engine events: a running FFmpeg conversion or merge finishes before the stop takes effect.
- On Linux, window text looks jagged, and Japanese, Chinese, Korean and emoji characters may be missing from titles, because the Tk of the uv-managed Python is built without Xft; downloads are not affected.

## Constraints

- `tkinter` imports only under `presentation/gui/`, and only when the window is started (lazy import from `cli.py` and the entry point), so the CLI never loads Tk.
- `presentation/gui/` never imports `yt_dlp`, `typer` or anything under `infrastructure/`; it gets services from `presentation/bootstrap.py`.
- At most one background operation at a time; no queue of downloads (F001 non-goal).
- Cookies stay opt-in per operation (F002); the window never preselects a browser and never stores the choice on disk.
- The launcher starts only the sibling `dubilant.exe` with the fixed argument `gui`; it never passes user input and never uses a shell.
- Partial-file cleanup, after a cancelled or failed download, deletes only files with a name yt-dlp writes for the media of that download. The adapter refuses to start when files with the output name exist, and files another program creates under other suffixes stay.

## Required updates (if accepted)

- `specs/ARCHITECTURE.md`: §4.4 lists the window next to the CLI; §5 adds cancellation to the port; §7 adds "Cancelled by the user".
- `specs/features/001-video-download.md`: §6 (Application Contracts) adds cancellation; FR-008 lists the new error.
- `specs/features/003-binary-distribution.md`: FR-002, FR-007, FR-008 and FR-012 as described in F004 §8.
- `README.md` and `PLAN.md` (the GUI replaces the "Optional TUI" item of V0.3 only if the owner agrees).
