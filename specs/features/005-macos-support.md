# Feature 005 — macOS Support

- **ID:** F005
- **Status:** Approved (2026-12-16; implementation in progress, see §11)
- **Version:** 1.0.0
- **Priority:** High
- **Related:** ADR 008; F002 (browser cookies), F003 (standalone executables), F004 (window); ADR 004 to 007

## 1. Overview

Publish `dubilant` as a macOS application. It opens the same Tkinter window as on Windows and Linux (F004), carries FFmpeg and Deno inside, and is built and tested by GitHub Actions.

## 2. Goals

- Let a non-technical person on a Mac open the window without a terminal, Python, FFmpeg or Deno.
- Reuse the window, the use cases and the CLI as they are.
- Run the project's tests and the smoke test on macOS in every pull request.
- Explain the macOS warning with steps that work on current versions.

## 3. Non-goals

- A native SwiftUI application.
- Apple signing, notarization, the App Store, DMG files, Homebrew packages and auto-update.
- universal2 builds, and Linux or Windows on arm64.
- Any change to the public CLI, or any new runtime dependency.
- A custom application icon.
- Intel Macs (decided in §10: Apple Silicon only).

## 4. Functional Requirements

### FR-001: Target

| Target | Runner | Archive | Minimum |
|---|---|---|---|
| macOS arm64 (Apple Silicon) | `macos-15` | `dubilant-X.Y.Z-macos-arm64.zip` | macOS 12 |

- Python 3.13 managed by uv: the macOS jobs set `UV_MANAGED_PYTHON=1`, because the runner also has its own, newer system Python. The `Justfile` sets it on a Mac. Linux and Windows keep their current behavior.
- The build fails if a bundled binary has another architecture or needs a system newer than macOS 12.

### FR-002: Application bundle

- `dubilant.app` is built with PyInstaller in onedir, windowed mode, from the same entry point as the other systems.
- `Info.plist` holds the project version, a fixed bundle identifier, `LSMinimumSystemVersion` 12.0 and `NSHighResolutionCapable`. These are set in the spec, before signing: editing the file later breaks the signature.
- Opened without arguments, it shows the window. `dubilant.app/Contents/MacOS/dubilant <command>` runs the CLI with the same output and exit codes.
- `secretstorage` must not be bundled.

### FR-003: Package

- The zip holds one folder with `dubilant.app` and the same license and README files as the other archives.
- It is created with `ditto`, which keeps symbolic links and permissions. Python's `zipfile` loses them and breaks the application.
- The smoke test runs on the application extracted from the final zip.

### FR-004: First opening

Since macOS 15, Control-click no longer bypasses Gatekeeper for such programs ([Apple](https://developer.apple.com/news/?id=saqachfa)). The README must use the steps of [Apple's support page](https://support.apple.com/pt-br/102445). Proposed text:

> **macOS: primeira abertura.** O aplicativo não é assinado pela Apple, então o Mac avisa na primeira vez.
>
> 1. Baixe o arquivo `.zip` somente da página de releases deste projeto e abra-o.
> 2. Arraste `dubilant` para a pasta **Aplicativos**.
> 3. Dê dois cliques em `dubilant`. Quando o aviso aparecer, feche-o sem mover o aplicativo para o Lixo.
> 4. Abra **Ajustes do Sistema → Privacidade e Segurança**, role até o fim e clique em **Abrir Mesmo Assim**. O botão fica disponível por cerca de uma hora.
> 5. Confirme com a senha do Mac e clique em **Abrir**.
>
> Depois disso, basta dar dois cliques. No macOS 14 ou anterior, também funciona clicar com o botão direito no aplicativo e escolher **Abrir**.

The README must never suggest turning Gatekeeper off. The exact warning text must be confirmed on a real Mac.

### FR-005: Window adjustments

- **Quit:** Cmd+Q, the menu and the Dock must go through `MainWindow.close`, by defining `::tk::mac::Quit`. Tk otherwise calls `exit` ([manual](https://www.tcl-lang.org/man/tcl9.0/TkCmd/tk_mac.html)), skipping the confirmation and cleanup of a running download.
- **Link menu:** open it with a secondary click and with Control-click. Tk 9 reports the secondary click as `<Button-3>`, which the window already uses; Control-click needs an extra binding.
- **Dark mode:** use no fixed colors. The window has none today; check the error details box.
- **Fonts:** no change. `fonts.py` acts only on X11, and the native Tk uses the system font.

### FR-006: FFmpeg and Deno

- FFmpeg, LAME and Opus are compiled in the build job from the sources pinned in ADR 008. Their hashes are checked before extraction.
- The download keeps certificate checking on. If Python cannot verify a certificate (the Opus download redirects to `ftp.osuosl.org`, which failed this way on the `macos-15` runner), the system `curl` downloads it with the operating system's trust store, and the pinned SHA256 still decides whether the file is kept.
- The build fails if `ffmpeg` or `ffprobe` is GPL or nonfree, or links to anything outside `/usr/lib` and `/System/Library`.
- Deno comes from the wheel locked in `uv.lock`.
- `THIRD_PARTY_NOTICES.md` describes the macOS builds separately, with the LAME and Opus licenses. A test keeps the table equal to the pins.
- Each release includes `dubilant-X.Y.Z-macos-ffmpeg-source.tar`, with the three source archives and the build script.

### FR-007: Browser cookies (F002)

No code change. yt-dlp already supports macOS, and the README must explain:

| Browser | What the user sees |
|---|---|
| Chrome, Edge, Brave and similar | macOS asks for permission to read the browser's key in the Keychain. If refused, the cookies are not read |
| Firefox | No Keychain request expected |
| Safari | macOS protects the file; the user may need to grant Full Disk Access |

Browser detection already has a macOS branch. It looks only in `/Applications`, not in `~/Applications`; this limit is accepted.

### FR-008: CI, build and release

| File | Change |
|---|---|
| `checks.yml` | Add `macos-15` to the test matrix, with `DUBILANT_REQUIRE_GUI_TESTS=1` and no Xvfb |
| `build-binaries.yml` | Add `macos-15`, the FFmpeg compilation and `secretstorage: forbidden`; expect the new archives |
| `release.yml` | Check and publish the macOS and FFmpeg source archives; mention macOS in the notes |
| `packaging/build.py` | New label, `.app` build, bundle checks, smoke test and `ditto` package. Skip the glibc check |
| `packaging/ffmpeg.toml` | macOS source pins |
| `Justfile` | macOS variants of `setup-build`, `binary` and `package` |

The tests and the build both run on `macos-15` (arm64), in the same `tests` matrix as Linux and Windows. There is no fallback job. macOS 26 is not tested by CI (see §10).

### FR-009: Smoke test on macOS

The existing checks of F003 FR-007 (version, help, FFmpeg, Deno and window self-tests with an empty `PATH`), plus:

- `codesign --verify --deep --strict` passes;
- architecture, minimum version and linked libraries follow FR-001 and FR-006.

## 5. Security and Legal Constraints

- No DRM circumvention or access-control bypass. No live downloads, cookies or accounts in CI.
- Users verify the download with `SHA256SUMS`. An ad-hoc signature does not prove who made the program.
- Only LGPL-compatible FFmpeg builds, with the corresponding source published. Not legal advice.
- Compilation runs without a shell and receives no user input. No new secret is needed.

## 6. Risks

| Risk | Effect | Response |
|---|---|---|
| The first opening confuses people | The friend gives up | Short steps with Apple's own labels; notarization can be revisited |
| A managed Mac forbids unsigned programs | It cannot be opened | Document; no workaround |
| Deno fails after being signed again | YouTube fails | The JavaScript self-test blocks the build |
| Window tests fail on the runner's desktop | CI fails | Task 1 finds out first. Tk's own CI runs its aqua tests on `macos-15` |
| Compiling FFmpeg is slow or breaks | Slower CI | Pinned sources; a cache is a later proposal |
| macOS asks again for folder or Keychain permission after an update (hypothesis) | Annoyance | Document if confirmed |
| `macos-15` is deprecated from 2027-08-02 and retired on 2027-11-29 | The tests and the build stop | Move the runner before that |

## 7. Implementation Tasks (in order)

Each task is small and keeps Windows and Linux green.

1. **Tests on macOS.** Add `macos-15` to `checks.yml`; fix tests that assume another system.
   *Accept:* all tests pass on three systems, and no window test is skipped on macOS.
2. **Window adjustments** (FR-005), with tests.
   *Accept:* on macOS, the Quit command calls `close()` and asks for confirmation during a download; Control-click opens the link menu; nothing changes on the other systems.
3. **FFmpeg from source.** Add the pins and a packaging command that downloads, verifies and compiles.
   *Accept:* a wrong hash stops before extraction; the result passes the FFmpeg self-test and the link, license, architecture and minimum version checks on `macos-15`.
4. **Build the application** (FR-002).
   *Accept:* `dubilant.app` is built with the right `Info.plist`; missing FFmpeg, Deno, Tk or solver files fail the build; the signature verifies.
5. **Smoke test and package** (FR-003, FR-009).
   *Accept:* every check passes on the application extracted from the zip, links and permissions included.
6. **Workflows and Justfile** (FR-008).
   *Accept:* CI produces the Linux, Windows and macOS archives, the FFmpeg source archive and a valid `SHA256SUMS`; the release fails if one is missing.
7. **Documentation.** README (download, first opening, terminal use, cookies), `THIRD_PARTY_NOTICES.md`, license texts and the specs of §9.
   *Accept:* the notices match the pins; no text still says macOS has no binary.
8. **Manual test on a Mac** (§8) with the CI archive, before the first release.
   *Accept:* the list is recorded with the macOS version and Mac model.

Intel was not approved. If it is proposed later, add its matrix entries in tasks 3 to 6; that build needs `nasm` on the runner, or FFmpeg without its x86 assembly.

## 8. Verified and Not Verified

**Verified from Linux:**
- Python 3.13 from uv carries Tcl/Tk 9.0.5 with the native macOS interface, not Apple's old Tk 8.5. Minimum: macOS 11.0 on arm64, 10.15 on x86_64.
- Deno 2.9.8 needs macOS 12.0 on both architectures.
- The pinned FFmpeg sources compile on Linux and pass the project's self-test.
- PyInstaller's source signs every collected binary ad hoc and warns about onefile `.app` bundles.
- Runner labels, retirement dates and Apple's opening steps, on the official pages linked here and in ADR 008.

**Hypotheses that CI will settle:**
- Window tests work on the runner without extra setup.
- FFmpeg compiles on macOS with Secure Transport and the macOS 12 target.
- Deno runs after PyInstaller signs it again.
- The windowed application prints CLI output in a terminal.
- Size: about 85 MB zipped and 185 MB installed (estimate from the Linux FFmpeg, the macOS Deno and the current Python files).

**Only a person with a Mac can verify:**
- [ ] Download with a browser, extract and open through the steps of FR-004.
- [ ] Look of the window in light and dark mode, on a Retina screen.
- [ ] Cmd+Q during a download.
- [ ] A real video and an audio-only download, and the permission request for the Downloads folder.
- [ ] Cookies from Chrome, Firefox and Safari.
- [ ] Behavior on macOS 12 to 14, if a tester has one.

## 9. Changes to Approved Texts (approved by the owner; applied)

| Text | Change |
|---|---|
| F003 §1, §3, FR-003, FR-005, FR-007, FR-008, FR-009 | Add macOS; remove it from the non-goals; allow compiling FFmpeg for macOS; list the new archives |
| F004 §3, FR-008, §7 | Remove "macOS" from the non-goals; add opening and testing on macOS |
| ADR 004, 005, 006 | Status note pointing to ADR 008 |
| `specs/ARCHITECTURE.md` §9 | Add macOS to "Distribution" |
| `README.md` | Replace "macOS e arm64 não têm binário"; add the steps of FR-004 |
| `PLAN.md` | Add this feature and its tasks |

## 10. Decisions of the Owner

The owner approved this feature, ADR 008 and the changes of §9 in writing on 2026-12-16, with these answers:

1. **FFmpeg:** compile it in our CI from the official source, with a fixed version and SHA256 and the LGPL license (no GPL).
2. **Macs:** Apple Silicon only (arm64, macOS 12 or later). No Intel build.
3. **First opening:** accept the steps of FR-004 in place of "right click → Open".
4. **Scope:** same Tkinter window, delivered as `dubilant.app` inside a `.zip` with FFmpeg and Deno inside; no Apple signing or notarization, only the local ad-hoc signature PyInstaller applies; the README explains the first opening (Ajustes do Sistema → Privacidade e Segurança → Abrir Mesmo Assim, then the Mac password).
5. **Test runner (2026-12-16):** the CI tests macOS on `macos-15` only. The owner removed `macos-26` (first planned for the tests) after three runs in which GitHub did not give a machine, and a fallback job did not work: the cancelled job left the reusable `Checks` workflow red and skipped `Binaries`. macOS 26 is therefore **not tested by CI**; it stays supported as "macOS 12 or later", unverified. GitHub has announced the deprecation of the `macos-15` runner image from 2027-08-02 and its end of support on 2027-11-29: move the runner before that.

## 11. Implementation Status

Tasks 1 to 7 are implemented in the repository and checked on Linux (tests, lint, types, workflow syntax). Everything that runs only on macOS (CI jobs on `macos-15`, the FFmpeg compilation, the `.app` build, signing, `ditto`, the smoke test) is **not verified yet**: the first CI run decides it. Task 8 belongs to a person with a Mac.

### Manual checklist on a Mac (task 8)

Record the macOS version, the Mac model and the CI run of the archive.

- [ ] Download the `.zip` with a browser (not `curl`), check it against `SHA256SUMS`, extract it and open the application through the steps of FR-004. Write down the exact warning text.
- [ ] Look at the window in light and dark mode, on a Retina screen: text readable, no clipped controls, error details box readable.
- [ ] Cmd+Q, the application menu and the Dock menu during a download: the confirmation appears; "no" keeps the download, "yes" stops it and leaves no partial files.
- [ ] Control-click and two-finger click on the link field open the paste menu.
- [ ] A real video download and an audio-only download (MP3 and M4A); the macOS permission request for the Downloads folder; the result plays.
- [ ] `dubilant.app/Contents/MacOS/dubilant --version` and `--help` print in Terminal with the same output as the other systems.
- [ ] Cookies from Chrome (Keychain prompt), Firefox and Safari (Full Disk Access).
- [ ] An age or login restricted public page that needs the YouTube solver (checks Deno after signing).
- [ ] Behavior on macOS 12 to 14, if a tester has one.
