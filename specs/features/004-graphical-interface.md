# Feature 004 — Desktop Window

- **ID:** F004
- **Status:** Approved
- **Version:** 1.3.0 (1.3.0 brings the window to macOS Apple Silicon, F005; 1.2.1 keeps the text of the Linux executable readable; 1.2.0 removed the files of a failed download and recorded the Linux font limitation)
- **Priority:** High
- **Related:** ADR 007; F001 (download, inspect, formats, progress), F002 (browser cookies), F003 (standalone executables)

## 1. Overview

Add a desktop window to `dubilant` that offers everything the CLI does, for people who never open a terminal. The window is built with Tkinter (ADR 007), lives only in the presentation layer and calls the same use cases as the CLI. It ships inside the existing standalone executables; on Windows a small launcher opens it without a terminal window.

## 2. Goals

- Paste a link, see its details and formats, and download video or audio only, with quality, audio extension and output folder, without a terminal.
- Show progress, and let the user cancel a download.
- Offer the optional browser cookies of F002 and the browser detection list.
- Keep the window responsive during every network operation.
- Keep the CLI, its options and its output unchanged.
- Add no runtime, dev or build Python dependency.

## 3. Non-goals

- Download queues, several downloads at once, batch or playlists (F001 non-goals).
- Saving settings or history to disk (F001 §7).
- A web interface or a terminal UI.
- Translating the CLI, or a translation framework for the window.
- Choosing a format by its ID (the CLI does not offer it either).
- Installers, Start-menu entries, Linux `.desktop` files and file associations.
- macOS Intel, and Linux or Windows arm64. (macOS Apple Silicon is in scope since F005; ADR 008.)
- Opening the output folder in the file manager (deferred by the owner).

## 4. User Interface

One window, minimum size 760 × 560, title `dubilant`. Sketch:

```
+-------------------------------------------------------------------+
| Link do vídeo   [ https://...                         ] [Ver detalhes] |
| Login do navegador [ Não usar (padrão)            v ]  (?)             |
+-------------------------------------------------------------------+
| Título: ...                  Plataforma: ...      Duração: 3:25    |
| Autor: ...                   Disponibilidade: ...                  |
| +---------------------------------------------------------------+ |
| | ID | Extensão | Resolução | Vídeo | Áudio | Tamanho aprox.    | |
| | .. | ..       | ..        | ..    | ..    | ..                | |
| +---------------------------------------------------------------+ |
+-------------------------------------------------------------------+
| (o) Vídeo   Qualidade [ Melhor disponível v ]                      |
| ( ) Só áudio   Formato do áudio [ mp3 v ]                          |
| Salvar em [ C:\Users\...\Downloads                ] [Escolher...]  |
|                                  [ Baixar ]   [ Cancelar ]         |
| [##################-----------]  62% · 2,1 MB/s · 14 MB de 23 MB · faltam 5 s |
| Status: Baixando...                                                |
+-------------------------------------------------------------------+
```

Tk's own dialogs (the close confirmation and the folder picker) are in Portuguese too. Tk built for Linux ships no translations, so the window registers them; Windows shows its native dialogs in the system language.

**Text size on Linux.** The Tk described below does not find its default font and falls back to a small bitmap that ignores the desktop's zoom. The window then asks by name for a scalable font that is installed (Liberation, DejaVu or Nimbus), at 11 pt, and scales its pixel sizes, the minimum size included, with the desktop's DPI. Without any of them, the small text stays. Windows is not affected and nothing changes there.

**Known limitation on Linux (accepted by the owner).** The Tk of the Python managed by uv, which the Linux executable carries, is built without Xft (the library that draws smooth, multi-language text). Text in the window looks jagged, and Japanese, Chinese, Korean and emoji characters may be missing from titles. The download is not affected. The build is left as it is. File names are simplified on every system, independently of this (F001 keeps yt-dlp's `restrictfilenames`): accents are stripped and those characters are left out.

### FR-001: Inspect and list formats

- "Ver detalhes" (or Enter in the link field) runs `InspectMedia` and shows title, platform, duration, author, availability and the format table.
- The format table is filled from `MediaInfo.formats`. `ListFormats` is not called separately: the adapter returns the same list from both, so one network round trip serves both views. The columns match `dubilant formats`.
- Text from the internet passes through the same control-character escaping as the CLI before it is shown.
- A right click on the link field opens a menu with "Recortar", "Copiar" and "Colar".

### FR-002: Download options

- Mode: "Vídeo" (default) or "Só áudio".
- Quality: "Melhor disponível" (`best`) and the resolutions accepted by `DownloadRequest` (144p to 4320p). The list comes from one domain constant shared with the validation, not a second copy.
- Audio extension: a read-only list with `mp3` (default), `m4a`, `opus`, `flac` and `wav`, enabled only in "Só áudio". Each one is converted with the bundled FFmpeg by the executable's self-test. Another extension cannot be typed, because it would fail only after the whole download. The CLI's `--audio-format` is unchanged.
- Output folder: the user's `Downloads` folder when it exists, otherwise the home folder; "Escolher..." opens the system folder picker. The CLI default (current directory) does not apply, because a double-clicked program has no meaningful current directory.
- Nothing is remembered after the window closes.

### FR-003: Browser cookies (F002)

- "Login do navegador" lists "Não usar (padrão)" followed by every identifier returned by `ListBrowsers`, with "(encontrado)" after those whose application was detected.
- "Não usar" is always selected when the window opens. The choice applies to "Ver detalhes" and "Baixar" while it stays selected, as if `--cookies-from-browser` were passed to each command.
- A help mark "(?)" explains, in one short text, that the login saved in the browser is used only for content the user may access, that it does not bypass DRM, and that detection does not guarantee the cookies can be read.
- The window never reads cookie databases itself and never writes the choice to disk.

### FR-004: Progress

- The progress bar is determinate when `DownloadProgress.percentage` is known and indeterminate otherwise.
- The text shows percentage, speed, downloaded and total size, and remaining time, whatever is known, in Brazilian Portuguese number format.
- After 100 %, while FFmpeg merges or converts, the bar turns indeterminate and the status reads "Finalizando (juntando áudio e vídeo)..." or "Convertendo o áudio...".
- At the end the status shows "Concluído" and the full path of the file, in a field the user can select and copy.

### FR-005: Cancellation

- "Cancelar" is enabled only while an operation runs.
- During a download it asks the engine to stop (FR-009). The status reads "Cancelando..." until the engine stops, then "Download cancelado. Nenhum arquivo foi mantido."
- During "Ver detalhes" it stops waiting: the window becomes usable at once and the late result is discarded.
- A running FFmpeg merge or conversion finishes before the stop takes effect; the status says so.

### FR-006: Responsiveness

- Every use case runs on a background thread; at most one runs at a time. While it runs, "Ver detalhes" and "Baixar" are disabled, and "Cancelar" is enabled.
- Results, errors and progress reach the window through a queue read every 100 ms. Several progress events within one read are collapsed to the latest.
- Closing the window during a download asks "Cancelar o download e sair?". On yes, the window disappears at once, requests cancellation, and the process stays until the download has stopped and its files are removed. Errors after that point are not shown.
- The process waits at most 60 seconds, so that no invisible process stays forever. Past the limit (a live stream downloaded through FFmpeg, a very long merge or conversion) it exits anyway: partial files may stay in the folder, and an FFmpeg process may keep running.

### FR-007: Errors

Every `DubilantError` is shown in the status area and in a dialog with a message chosen by its class; the original English text is under "Detalhes". The exception is `DownloadCancelled`, which the user asked for: it only sets the status line, with no dialog, and the progress bar and text are cleared.

| Error class | Message |
|---|---|
| `InvalidMediaUrl` | O link não parece válido. Copie o endereço completo do vídeo. |
| `UnsupportedPlatform` | Só links do YouTube e do Reddit são aceitos. |
| `InvalidDownloadOptions` | Alguma opção do download não é válida. |
| `InvalidBrowserConfiguration` | Esse navegador não pode ser usado para o login. |
| `MediaUnavailable` | Não foi possível abrir esse vídeo. Confira sua internet; ele também pode ter sido removido ou ser privado. |
| `AuthenticationRequired` | O site pediu login para esse vídeo. Se você tem acesso a ele, escolha seu navegador em "Login do navegador" e tente de novo. |
| `FormatUnavailable` | Essa qualidade não existe para esse vídeo. Escolha outra. |
| `MissingDependency` | Falta um componente necessário (FFmpeg ou Deno). |
| `OutputDirectoryError` | Não foi possível gravar na pasta escolhida. |
| `OutputAlreadyExists` | Esse arquivo já existe na pasta e não foi alterado. |
| `DownloadFailed` | O download falhou. Tente de novo. |
| `DownloadCancelled` | Download cancelado. Nenhum arquivo foi mantido. |
| any other `DubilantError` | Não foi possível concluir a operação. |

- A download that fails removes the files it created before the error reaches the window (F001 FR-008), so trying again starts clean. If a file cannot be removed, "Detalhes" says so after the original reason.

- The `AuthenticationRequired` message mirrors the adapter's English text, which names the CLI flag: it points to the window's own option instead, and keeps the "only for media you may access" condition.
- Any other exception from a background operation does not close the window: it shows "Erro inesperado" with the exception class name and message under "Detalhes", and the window stays usable. No traceback is written to disk.

### FR-008: Starting the window

- `dubilant gui` opens the window. It is a new CLI command with no options.
- The standalone executable started with no arguments opens the window. A Python installation started with no arguments keeps printing help.
- When no display is available, or Tk cannot be imported, `dubilant gui` prints one English line (`No graphical display is available. Use 'dubilant --help' for terminal commands.` or `The window needs Tkinter, which this Python installation does not include.`) and exits with code 1, without a traceback.
- On Windows the archive contains `dubilant-gui.exe`, a windowed launcher that starts `dubilant.exe gui` from its own folder with `CREATE_NO_WINDOW` and exits. If `dubilant.exe` is missing it shows a message box and exits with code 1.
- On Windows the window enables DPI awareness before creating Tk, if manual testing shows blurry text without it.
- On macOS (F005) the application `dubilant.app` shows the window when opened without arguments, and runs the CLI when given arguments. Cmd+Q, the application menu and the Dock go through the same close confirmation (`::tk::mac::Quit`), and Control-click opens the link menu like the secondary click.

### FR-009: Cancellable download port

- `application/ports.py` adds `class CancelSignal(Protocol): def is_set(self) -> bool`.
- `VideoDownloader.download(request, progress=None, cancel=None)` and `DownloadVideo.execute(request, progress=None, cancel=None)` gain the optional `cancel` argument. Existing callers are unchanged.
- `domain/errors.py` adds `DownloadCancelled(DubilantError)`.
- The yt-dlp adapter:
  - checks the signal before starting the transfer, on every progress and post-processor event, and on every engine log message, which is all that happens between two requests while no data arrives;
  - when set, raises yt-dlp's own cancellation there, which stops the engine;
  - catches yt-dlp's `DownloadCancelled`, which is not a `DownloadError` and is not caught today;
  - refuses to start when a file or link, even a broken one, is named after the expected output stem;
  - on cancel or failure, looks at the same entries and deletes only those with a name yt-dlp writes for this media (media extension, stream, temporary and partial suffixes), so that subtitles, notes or other files another program created during the download stay;
  - retries a failed request 3 times and fails, instead of skipping a fragment that is still unavailable, so a truncated file is not reported as success;
  - raises the domain `DownloadCancelled`, or the domain error of the failure.
- With no network at all, a download is reported as failed after about 80 seconds (4 attempts of 20 seconds each, measured with a local server).
- No yt-dlp type crosses the port.

## 5. Architecture

```
presentation/
  cli.py ──── `gui` command (lazy import) ──┐
  gui/app.py      run_gui(): display check, Tk root, main loop
  gui/window.py   widgets only, Tk thread only
  gui/worker.py   one background thread, queue of events (no Tk import)
  gui/texts.py    pt-BR strings, error-class → message (no Tk import)
  formatting.py   bytes, duration, safe text (moved from cli.py, shared)
  bootstrap.py ── build_services(cookies) ── application use cases ── ports ── adapter
```

- `worker.py` and `texts.py` do not import `tkinter`, so they are tested on every runner without a display.
- `window.py` holds no rule that the domain already holds: it builds a `DownloadRequest` and shows the error the domain raises.
- `formatting.py` receives `_format_bytes`, `_format_duration` and `_safe_terminal_text` from `cli.py` unchanged; the CLI output does not change.
- Services are built per operation with the cookie choice of that moment, as the CLI does per command.

## 6. Security and Legal Constraints

- No shell; no subprocess in the window. The only new process start is the Windows launcher, with a fixed path and argument.
- Cookies: opt-in per operation, never preselected, never stored, never logged (F002).
- The clipboard is never read automatically; the user pastes.
- Metadata from the internet is escaped before display.
- The folder chosen in the picker goes through the same adapter checks as `--output`.
- Cleanup after a cancelled or failed download deletes only the files of that download (FR-009). Downloading the same media into the same folder from two places at once is not supported: their file names are the same.
- Tkinter and Tcl/Tk are under PSF and BSD-style licenses; no new notice obligation beyond the Python runtime already shipped. This is not legal advice.

## 7. Testing Strategy

- **Without a display (every runner):**
  - `worker.py`: events arrive in order; a second operation is refused while one runs; exceptions become error events.
  - `texts.py`: every `DubilantError` subclass has a message (the test walks `__subclasses__()`).
  - `formatting.py`: the CLI tests keep passing unchanged.
  - Port: `DownloadVideo` forwards `cancel`.
  - Adapter, with a fake engine: cancellation and failure remove only the matching files; a file with another stem survives; a successful download keeps its file.
  - Adapter, with the real yt-dlp and a local server that stops delivering a part: the download fails, leaves no file of its own and succeeds when tried again.
  - CLI: `dubilant gui` with Tk import failing, or with no display, exits 1 with the one-line message.
- **With a display:** `tests/presentation/gui/test_window.py`, marked `gui`, builds the window withdrawn, fills it from fake services, runs inspect, download with fake progress, cancel and error flows through `update()`, then destroys it.
  - Linux CI runs pytest under `xvfb-run -a`.
  - Windows runners have a desktop session.
  - Locally, without a display, the tests are skipped. In CI, `DUBILANT_REQUIRE_GUI_TESTS=1` turns that skip into a failure, so a broken Xvfb cannot hide them.
- **Frozen executable smoke (F003 FR-007 additions):**
  - `--help` lists `gui`.
  - With `_DUBILANT_GUI_SELFTEST=1` and no arguments (or only `gui`, which the Windows launcher passes), the executable builds the window withdrawn with fake services, processes pending events, destroys it and prints `GUI self-test passed`. On Linux it runs under `xvfb-run -a`.
  - Linux, with `DISPLAY` and `WAYLAND_DISPLAY` removed: `dubilant gui` exits 1 with the one-line message and no traceback.
  - Windows: `dubilant-gui.exe` is a windowed program (PE subsystem 2). With `_DUBILANT_GUI_SELFTEST=1` it starts `dubilant.exe gui`, waits and returns its exit code.
- No test opens a real link, uses real cookies or downloads real media.

## 8. Changes to F003, the Build and the Release

| Item | Change |
|---|---|
| FR-002 entry point | `packaging/pyinstaller_entry.py`: self-test variables first (existing, then GUI), then no arguments opens the window, otherwise the CLI. |
| FR-002 build | `build.py build` checks that `_tkinter`, the Tcl/Tk libraries and their data are in the executable. On Windows it adds `--hide-console hide-early` to `dubilant.exe` and builds `dubilant-gui.exe` (`--onefile --windowed`, from `packaging/gui_launcher.py`). |
| FR-003 glibc | No change; the Tcl/Tk libraries measured need glibc 2.15. |
| FR-007 smoke | Additions in §7. The Linux smoke step runs under `xvfb-run -a`, after installing `xvfb` if the runner lacks it. |
| FR-008 contents | The Windows archive adds `dubilant-gui.exe`. The Linux archive is unchanged. The macOS archive holds `dubilant.app` (F005). |
| FR-009 release | No workflow input changes. The release notes mention the window. |
| FR-012 docs | README: how to open the window ("Windows: abra `dubilant-gui.exe`"; "Linux: `./dubilant` sem argumentos"), the display requirement on Linux, and the SmartScreen warning for both executables. |
| CI (`checks.yml`) | Linux pytest under `xvfb-run -a` with `DUBILANT_REQUIRE_GUI_TESTS=1`; Windows pytest with the same variable. |

## 9. Size and Start-up Impact

Measured with minimal programs (ADR 007), Linux x86_64, CPython 3.14.10, PyInstaller 6.22.3: Tkinter adds 3.6 MB to the executable and 8.8 MB to what is unpacked on every run.

Projected for `dubilant` (not measured on the real build):

| | Today | With the window |
|---|---|---|
| Linux executable | 149.7 MB | about 153 MB |
| Linux archive (CI) | 142 MB | about 146 MB |
| Windows archive (CI) | 130 MB | about 134 MB plus the launcher (estimated 7–10 MB) |
| Unpacked per run (Linux) | 346 MB | about 355 MB |

The window itself appears after the usual start-up of the executable (about 1.5 s on Linux; Windows not measured).

## 10. Acceptance Criteria

- [ ] `pyproject.toml` and `uv.lock` gain no dependency.
- [ ] `tkinter` is imported only under `src/dubilant/presentation/gui/`. `yt_dlp`, `typer` and `dubilant.infrastructure` are not imported there. A test checks the imports.
- [ ] `dubilant --help`, `inspect`, `formats`, `download` and `browsers` produce the same output as before. The existing CLI tests pass unchanged.
- [ ] `dubilant --help` lists `gui`. `dubilant gui` without a display, or without Tk, exits 1 with the one-line message and no traceback.
- [ ] With fake services, the window shows details and formats, downloads with progress, and shows each error class with its message from FR-007.
- [ ] While a fake download runs, the window keeps processing events: a test advances the loop and sees the progress text change.
- [ ] Cancelling a fake download raises `DownloadCancelled`. The files yt-dlp writes are removed and other files in the folder stay, including ones named after the media.
- [ ] A failed download keeps its original error, removes only the files it created, and can be tried again. A missing part is never reported as success.
- [ ] The browser list starts at "Não usar (padrão)" every time the window opens. No file is written outside the chosen output folder.
- [ ] The GUI tests run, not skip, on the Linux (Xvfb) and Windows CI runners.
- [ ] The frozen executables pass the GUI smoke checks of §7 on `ubuntu-22.04` and `windows-latest`. The glibc check still passes at 2.35.
- [ ] Manual, on a Windows 11 machine with default settings: double-clicking `dubilant-gui.exe` opens the window with no terminal window, and text is sharp at 150 % scaling.
- [ ] Manual, on Linux: `./dubilant` with no arguments opens the window.
- [ ] Manual, with real links: one YouTube video and one Reddit share link download through the window, and a download cancelled halfway leaves no file.

## 11. Implementation Tasks (in order)

1. **Shared formatting.** Move the three formatting helpers out of `cli.py` with no change in output.
   Files: `src/dubilant/presentation/formatting.py` (new), `src/dubilant/presentation/cli.py`, `tests/test_cli.py` (unchanged, must pass).
2. **Quality choices constant.** Expose the accepted qualities as one tuple and build the validation pattern from it.
   Files: `src/dubilant/domain/models.py`, `tests/domain/`.
3. **Cancellable port.** Add `CancelSignal`, `DownloadCancelled`, the optional `cancel` argument, and adapter cancellation with cleanup.
   Files: `src/dubilant/application/ports.py`, `src/dubilant/application/use_cases.py`, `src/dubilant/domain/errors.py`, `src/dubilant/infrastructure/downloaders/yt_dlp_adapter.py`, `tests/application/`, `tests/infrastructure/`. Spec updates first: ARCHITECTURE §5/§7, F001 §6 and FR-008.
4. **Worker and texts.** Background-thread runner with a queue of events, and pt-BR strings with the error map.
   Files: `src/dubilant/presentation/gui/__init__.py`, `gui/worker.py`, `gui/texts.py`, `tests/presentation/gui/test_worker.py`, `tests/presentation/gui/test_texts.py`.
5. **Window.** Widgets, the 100 ms queue poll, the flows of FR-001 to FR-007, and the close confirmation.
   Files: `src/dubilant/presentation/gui/window.py`, `gui/app.py`, `tests/presentation/gui/test_window.py`, and the `gui` marker in `pyproject.toml` `[tool.pytest.ini_options]`.
6. **`gui` command.** Lazy import, display and Tk checks, and the one-line errors.
   Files: `src/dubilant/presentation/cli.py`, `tests/test_cli.py`.
7. **Frozen entry and Windows launcher.** No arguments opens the window; the GUI self-test variable; a launcher that starts `dubilant.exe gui` without a window.
   Files: `packaging/pyinstaller_entry.py`, `packaging/gui_launcher.py` (new), `packaging/gui_selftest.py` (new).
8. **Build, smoke and package.** The Tk bundle check, `--hide-console`, the launcher build, the GUI smoke checks, and the launcher in the Windows archive.
   Files: `packaging/build.py`, `tests/test_packaging_build.py`.
9. **Workflows.** Xvfb on Linux for pytest and smoke, and `DUBILANT_REQUIRE_GUI_TESTS=1`.
   Files: `.github/workflows/checks.yml`, `.github/workflows/build-binaries.yml`.
10. **Documents.** Update the ARCHITECTURE sections named in ADR 007, F003 (FR-002, FR-007, FR-008, FR-012), README and PLAN; set F004 and ADR 007 to their approved states.
    Files: `specs/ARCHITECTURE.md`, `specs/features/003-binary-distribution.md`, `README.md`, `PLAN.md`.

Tasks 1 to 3 change no behavior visible in the CLI and can be reviewed on their own.

## 12. Verified and Not Verified

Verified while writing this draft (Linux x86_64, outside the project, in a temporary directory):
- PyInstaller 6.22.3 freezes a ttk program with the Tk 9.0 of uv-managed CPython 3.14.10. The executable loads Tcl and Tk and reaches the display connection. It bundles no host library, and its Tk files need glibc 2.15.
- PySide6-Essentials 6.12.1 freezes and runs offscreen. The default hooks pull `libgtk-3` and other libraries from the build machine. The wheel needs glibc 2.34.
- Sizes and start times in ADR 007.
- yt-dlp from `uv.lock` (2026.12.6): raising its `DownloadCancelled` from a progress hook stops a local HTTP download. `YoutubeDL.download` re-raises it (it is not a `DownloadError`), and a `.part` file of 2,096,128 bytes is left behind.
- Fedora's system Python 3.15 has no `tkinter` unless `python3-tkinter` is installed.

Not verified:
- A Tk window on a real display, its look on Linux and Windows, and HiDPI on Windows.
- Anything on macOS: the look of the window in light and dark mode, Cmd+Q, Control-click and the first opening (F005 §11 lists the manual checks).
- Anything on Windows: the size of Tk and of the launcher, start time, `--hide-console` on Windows 10, `CREATE_NO_WINDOW` with a onefile child, and Defender or SmartScreen.
- The Tk version in the CPython 3.13 that CI installs.
- Xvfb availability on the `ubuntu-22.04` runner.
- The size of the real `dubilant` executable with the window (§9 is a projection).
- Double-click start from Linux file managers.
- Cancellation during FFmpeg post-processing with real media.
- Removal of the files of a failed download on Windows, where an open file cannot be deleted.
- Missing parts in downloads that yt-dlp hands to FFmpeg (live streams and some HLS): FFmpeg may skip them. QA reproduced this with a local server, and also a truncated file reported as success when the server sends no file size.
