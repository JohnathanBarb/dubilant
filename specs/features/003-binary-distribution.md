# Feature 003 — Standalone Binary Distribution

- **ID:** F003
- **Status:** Approved
- **Version:** 1.2.0 (1.1.0 bundles FFmpeg, ADR 005; 1.2.0 bundles Deno and the YouTube solver scripts, ADR 006; 1.3.0 adds the desktop window, ADR 007; 1.4.0 adds macOS Apple Silicon, F005 and ADR 008)
- **Priority:** High
- **Target release:** 1.0.0 (first published release); bundled FFmpeg and Deno in the release after it
- **Related:** ADR 004, ADR 005, ADR 006, ADR 007, ADR 008; F002 (optional `secretstorage` extra); F004 (desktop window); F005 (macOS)

## 1. Overview

Distribute `dubilant` as a standalone executable for Linux x86_64 and Windows x86_64, built and published by GitHub Actions, together with a continuous-integration workflow and a manual release workflow that bumps the version, tags it and publishes a GitHub Release.

The executable is produced with PyInstaller in `--onefile` mode (ADR 004) and carries FFmpeg (ADR 005), Deno and the YouTube solver scripts (ADR 006) inside it. The CLI, its commands and options are the same as in the Python installation. Distribution is a packaging concern; the only change it needs under `src/` is that the frozen program finds its own FFmpeg and Deno and hands them to yt-dlp.

## 2. Goals

- Let users run `dubilant` without installing Python, uv, FFmpeg or Deno.
- Build each binary natively on its target operating system.
- Prove each binary works (offline smoke test) before anything is published.
- Make a release a single manual action with a controlled version bump.
- Keep `pyproject.toml` the only source of the version.
- Publish verifiable artifacts (`SHA256SUMS`).

## 3. Non-goals

- Linux and Windows arm64 builds, and macOS Intel builds. (macOS Apple Silicon is in scope since F005; ADR 008.)
- Windows code signing, and Apple signing and notarization of the macOS application (documented as a risk; possible follow-up feature). The macOS application only has the local ad-hoc signature that PyInstaller applies.
- Linux compatibility below glibc 2.35 (for example RHEL 8/9 through a manylinux container).
- GPL or nonfree FFmpeg builds, and building FFmpeg in this repository for Linux and Windows. (The macOS FFmpeg is compiled in this project's CI from pinned official sources; F005 and ADR 008.)
- Installers, auto-update, package-manager packages, PyPI publication.
- Any change to CLI interfaces, any runtime dependency other than `yt-dlp-ejs` (FR-013), and any change to `src/` other than FR-005 and FR-013. The desktop window and its `gui` command are specified in F004; this feature only packages them.
- Live downloads in any workflow.

## 4. Functional Requirements

### FR-001: PyInstaller as a build-only dependency

- PyInstaller is declared only in the `build` dependency group of `pyproject.toml` as `pyinstaller>=6.22,<7` and locked in `uv.lock`. The same group holds `deno` (FR-013).
- It is not in `[project].dependencies`, in any optional extra, or in the `dev` group, and the default `uv sync --locked` does not install it.
- Builds install it explicitly with `--group build`.

### FR-002: Entry point and build options

- `packaging/pyinstaller_entry.py` imports the Typer `app` from `dubilant.presentation.cli` and calls `app(prog_name="dubilant")`, so help text shows `Usage: dubilant` regardless of the file name. It looks first at the self-test variables (packaging, then window); without them, no arguments opens the window (the `gui` command) and any argument goes to the CLI.
- `packaging/build.py` generates a PyInstaller spec (`--onefile --name dubilant --copy-metadata dubilant`, plus the FFmpeg files of FR-005 and Deno of FR-013), removes from it the second copy of the FFmpeg libraries and `libmvec`, and builds from it. The spec is not committed. The script also provides the `fetch-ffmpeg`, `smoke`, `glibc` and `package` subcommands used by the workflows. It never invokes a shell, and only `fetch-ffmpeg` uses the network.
- When `_DUBILANT_PACKAGING_SELFTEST` is set and there are no arguments, the entry point runs `packaging/ffmpeg_selftest.py` and then `packaging/javascript_selftest.py` instead of the CLI (FR-007).
- When `_DUBILANT_GUI_SELFTEST` is `1` and there are no arguments, the entry point runs `packaging/gui_selftest.py` (FR-007).
- `build` fails unless `_tkinter`, the Tcl and Tk libraries and their data are in the executable.
- On Windows, `build` adds `--hide-console hide-early` to `dubilant.exe` (it hides the console only under Windows Console Host) and also builds `dubilant-gui.exe` (`--onefile --windowed`, from `packaging/gui_launcher.py`), a launcher that starts `dubilant.exe gui` from its own folder with `CREATE_NO_WINDOW`, never through a shell, and passes no user input.
- Package metadata is copied so `dubilant --version` reports the project version through `importlib.metadata`. No hidden imports are added unless the smoke test requires them.

### FR-003: Targets

| Target | Runner | Archive |
|---|---|---|
| Linux x86_64 | `ubuntu-22.04` (glibc 2.35) | `dubilant-X.Y.Z-linux-x86_64.tar.gz` |
| Windows x86_64 | `windows-latest` | `dubilant-X.Y.Z-windows-x86_64.zip` |
| macOS arm64 (Apple Silicon), macOS 12 or later | `macos-15` | `dubilant-X.Y.Z-macos-arm64.zip` (holds `dubilant.app`) and `dubilant-X.Y.Z-macos-ffmpeg-source.tar` |

- Each binary is built on its native runner with Python 3.13.
- The Linux binary requires glibc 2.35 or newer; the workflow fails if the executable or any shared library bundled into it (read from PyInstaller's `Analysis-00.toc`) references a newer glibc symbol version (`packaging/build.py glibc`). The check fails if the FFmpeg files of FR-005 or Deno of FR-013 are not part of that analysis.
- macOS (F005, ADR 008): the application is built in onedir windowed mode, not `--onefile`; the glibc check does not apply; the build job compiles FFmpeg first and the smoke test runs on the final zip.
- If `ubuntu-22.04` is retired by GitHub, the runner choice must be revisited through a new decision before changing it.

### FR-004: `secretstorage` in the Linux binary

- The Linux binary is built with the `browser-cookies` extra (`uv sync --locked --group build --extra browser-cookies`) so that `--cookies-from-browser` can use the desktop keyring. A frozen executable cannot install the extra afterwards.
- The Windows and macOS binaries are built without the extra, and `secretstorage` must not be bundled in them.
- This is a packaging exception for the executable only. F002 behavior is unchanged: cookies are used only when `--cookies-from-browser` is passed, and the extra remains optional and Linux-only for Python installations.
- The build verifies the policy: `secretstorage` appears in the frozen-module table on Linux and PyInstaller does not report it as a missing module; it is absent on Windows and macOS.

### FR-005: FFmpeg

Both executables contain `ffmpeg`, `ffprobe` and their shared libraries under `ffmpeg/` (ADR 005).

- **Source:** LGPL shared builds of FFmpeg 8.1 from BtbN/FFmpeg-Builds. `packaging/ffmpeg.toml` pins the tag, file names and SHA256; `latest` is never used.
- **Verification:** `fetch-ffmpeg` keeps a download only if its hash matches, and `build` checks the hash again before extracting the listed files only.
- **Build gate:** the build fails if any of those files is missing from the executable, or if an FFmpeg library is in it twice.
- **Discovery:** the frozen program prefers the bundled FFmpeg over `PATH` and passes its directory to yt-dlp as `ffmpeg_location`. Python installations keep using `PATH` only.
- **Review:** the pin is checked at every release. Month-end autobuilds are kept for two years.
- **macOS (F005, ADR 008):** BtbN has no macOS build, so the macOS FFmpeg (with LAME and Opus) is compiled in the build job from the official sources pinned in `packaging/ffmpeg.toml` (`[macos-source.*]`), each checked against its SHA256 before extraction. It must be LGPL, with MP3, Opus and HTTPS, arm64, linking only to system libraries.

### FR-006: Continuous integration

`ci.yml` runs on pull requests and on pushes to `main`:

- `uv sync --locked` and `uv run pytest` on Ubuntu and Windows.
- `uv run ruff check .`, `uv run ruff format --check .` and `uv run pyrefly check` on Ubuntu.
- After the checks pass, the reusable binary build (FR-007).

### FR-007: Reusable binary build and offline smoke test

`build-binaries.yml` (`workflow_call`) builds the binaries for every target (Linux, Windows and macOS), runs the smoke test on each, packages them and produces `SHA256SUMS`. The smoke test uses no network and downloads no media:

- `dubilant --version` prints exactly `dubilant <version in pyproject.toml>`.
- `dubilant --help` exits 0, shows `Usage: dubilant` and lists `inspect`, `formats`, `download`, `browsers` and `gui`.
- `dubilant browsers` exits 0.
- `dubilant inspect https://example.com/x` exits 1 (unsupported platform) without a traceback.
- With an empty `PATH`, the self-test inside the executable exits 0: the program finds its bundled FFmpeg; `ffmpeg` and `ffprobe` run and are not GPL or nonfree; the `libmp3lame` encoder exists; and, through the yt-dlp adapter with synthetic local media, video and audio are merged and audio is converted to MP3.
- In the same run: yt-dlp accepts the bundled Deno as a supported runtime, loads the solver scripts of `yt-dlp-ejs` with the hashes it expects, and Deno runs them on a tiny stand-in for the YouTube player script.
- With `_DUBILANT_GUI_SELFTEST=1` and no arguments, the executable builds the window withdrawn with fake services, processes pending events, destroys it and prints `GUI self-test passed`. It is never skipped, so it needs a display: on Linux the workflow installs `xvfb` if needed and runs the smoke test under `xvfb-run -a`.
- Linux, with `DISPLAY` and `WAYLAND_DISPLAY` removed: `dubilant gui` exits 1 with a one-line message and no traceback.
- Windows: `dubilant-gui.exe` is a windowed program (PE subsystem 2). With `_DUBILANT_GUI_SELFTEST=1` it starts `dubilant.exe gui`, waits and returns its exit code.

The smoke test runs the executable with a plain-output environment: variables that make Typer and Rich force terminal output (`GITHUB_ACTIONS`, `FORCE_COLOR`, `PY_COLORS`, `CLICOLOR_FORCE` and similar) are removed, `NO_COLOR=1`, `COLUMNS=200` and `TERM=dumb` are set, and ANSI sequences are stripped from the `--help` text before it is checked. Without this, `--help` is colored on GitHub Actions runners and the `Usage: dubilant` check fails.

### FR-008: Package contents

- Each archive contains one top-level directory named like the archive without its extension, holding only the executable (`dubilant` or `dubilant.exe`), `LICENSE`, `README.md`, `THIRD_PARTY_NOTICES.md` and `licenses/` (LGPL v3, GPL v3, Deno, V8, ICU, Apache 2.0 and yt-dlp-ejs texts). The Windows archive also holds `dubilant-gui.exe` (FR-002). No separate FFmpeg or Deno files.
- macOS: see F005 FR-003 and FR-006; the zip also holds the LAME and Opus license texts, and the release has the FFmpeg source `.tar`.
- `SHA256SUMS` lists every archive (Linux, Windows, macOS and the FFmpeg source) and is verifiable with `sha256sum -c SHA256SUMS`.

### FR-009: Manual release workflow and versioning

`release.yml` is started manually (`workflow_dispatch`) from `main` with these inputs:

- `bump`: `patch`, `minor`, `major` or `current`.
- `version`: optional explicit version. When set it takes precedence over `bump` and must match strict `X.Y.Z` semantic versioning (no `v` prefix, pre-release or build suffix, or leading zeros). The workflow does not check that it is greater than the current version; only an existing tag is refused.

Flow:

1. **Prepare:** compute the target version (`uv version --bump <bump> --dry-run`, or the explicit version, or the current one), validate it, and fail if the tag `vX.Y.Z` already exists.
2. **Gates:** run the same checks as CI against the base commit.
3. **Build:** apply the version with `uv version`, build, smoke-test and package every binary (including the macOS application and the FFmpeg source archive), and create `SHA256SUMS`.
4. **Publish**, only if every earlier job succeeded: apply the same version, create the commit `Release vX.Y.Z` that changes only the version lines of `pyproject.toml` and `uv.lock`, create the annotated tag `vX.Y.Z`, push both with `git push --atomic`, then create the GitHub Release with the archives of every target, the macOS FFmpeg source `.tar` and `SHA256SUMS`.

If any step before publishing fails, nothing is committed, tagged or released. If the base `main` moved while the workflow was running, the atomic push is rejected and nothing is published. The first release is `1.0.0`, created with `version: 1.0.0`.

### FR-010: Publishing credentials

`main` is protected, with an exception for the release bot:

- The push of the release commit and tag uses a repository **deploy key** with write access (secret `RELEASE_DEPLOY_KEY`), used only by the checkout in the publish job, never the default `GITHUB_TOKEN`. The deploy key must be allowed to bypass the branch ruleset (and the tag ruleset for `v*`, when one exists).
- `gh release create` uses the default `GITHUB_TOKEN` with `contents: write`, only in the publish job.
- The release workflow fails early, before any build, if the secret is not configured.
- No credential is stored in the repository. The README documents the setup (see section 6).

### FR-011: Workflow security

- `permissions: {}` at the top of every workflow, with the minimum `contents: read` per job, except `contents: write` in the publish job only.
- Every third-party action is pinned by full commit SHA, with the version in a comment. Dependabot updates the actions.
- `persist-credentials: false` on every checkout except the publish job, which needs the deploy key to push.
- No `pull_request_target`. Workflow inputs and context values reach scripts through `env:`, never through direct expression interpolation in `run:`.
- `concurrency` group `release` prevents two releases running at once.
- Dependency caches are disabled.

### FR-012: Documentation

The README documents downloading and verifying the binary, the bundled FFmpeg, Deno and their licenses, reviewing the FFmpeg pin at each release, the minimum glibc, the unsigned-binary SmartScreen warning (for both Windows executables), how to open the window on each system and the display it needs on Linux, the `TMPDIR` workaround for a `noexec` `/tmp`, and the release process including the deploy key setup.

## 5. Security and Legal Constraints

- No DRM circumvention or access-control bypass is introduced.
- Workflows never run live downloads, never use cookies or accounts, and never log credentials.
- Binaries are unsigned in this feature; users verify integrity with `SHA256SUMS`.
- The binary embeds third-party packages under their own licenses (for example MIT, BSD, Apache-2.0). `THIRD_PARTY_NOTICES.md` covers FFmpeg, Deno and yt-dlp-ejs (license, origin and source of the exact version); it does not name each Rust library inside Deno, and a consolidated notice for the Python packages is still a follow-up.
- FFmpeg archives are untrusted until their SHA256 matches the pin, and only expected file names are extracted from them.

## 5a. Bundled Deno and solver scripts

### FR-013: Deno and yt-dlp-ejs

Both executables contain Deno under `deno/` and the solver scripts of `yt-dlp-ejs` (ADR 006).

- **Versions:** `yt-dlp-ejs` is a runtime dependency at exactly the version the locked yt-dlp requires; `deno` is in the `build` group only, at the version yt-dlp pins. A test fails if they drift.
- **Source:** the official `deno` wheel on PyPI, with hashes pinned in `uv.lock`.
- **Build gate:** the build fails if Deno does not report the locked version, or if Deno or a solver script is missing from the executable.
- **Discovery:** the frozen program passes the path of its own Deno to yt-dlp (`js_runtimes`) and never takes one from `PATH` or the current directory. Python installations keep the default of yt-dlp.
- **No downloads at run time:** `remote_components` stays disabled.

## 6. Release Prerequisites (one-time, by the repository owner)

1. Generate a key without passphrase: `ssh-keygen -t ed25519 -N "" -C "dubilant-release" -f dubilant_release_key`.
2. Repository **Settings → Deploy keys → Add deploy key**: paste `dubilant_release_key.pub` and enable **Allow write access**.
3. Repository **Settings → Secrets and variables → Actions → New repository secret**: name `RELEASE_DEPLOY_KEY`, value the full content of the private file `dubilant_release_key`.
4. Delete the local key files after storing them.
5. In the ruleset of `main`, allow the deploy key to bypass it; do the same for the tag ruleset for `v*`, if any.

The GitHub documentation checked while writing this spec lists deploy keys as a ruleset bypass actor only for GitHub Enterprise Server. Whether the option is available on github.com for this repository is **not verified**; if it is not offered, the fallback is a GitHub App with bypass permission, which requires a spec revision.

## 7. Testing Strategy

- A pytest test verifies that PyInstaller is only in the `build` group and not in the default dependencies, extras or locked default groups (`tests/test_optional_dependencies.py`).
- pytest covers FFmpeg and Deno discovery, `js_runtimes`, the versions that must follow yt-dlp, `ffmpeg_location`, hash verification, member selection, the bundle and glibc checks, package contents and the notices matching the pins.
- The offline smoke test (FR-007) is run by CI on both operating systems for every pull request.
- Workflow YAML is validated syntactically; the commit, tag and atomic-push logic is exercised locally against a throwaway bare repository.
- No test or workflow depends on live third-party services, real accounts or private content.

## 8. Acceptance Criteria

- [x] PyInstaller is not in `[project].dependencies` and is not installed by the default `uv sync --locked`; a test verifies it.
- [x] The Linux executable builds locally, `--version`, `--help`, `browsers` and `inspect` behave as in FR-007, and `secretstorage` is bundled and not reported missing.
- [x] The release archive contains only the executable, `LICENSE` and `README.md`, and `sha256sum -c SHA256SUMS` passes locally for the Linux archive.
- [x] The diff does not touch `src/`.
- [ ] A pull request fails if any gate fails; pytest runs on Ubuntu and Windows (verified on the first CI run).
- [ ] The smoke test passes on Windows and on the `ubuntu-22.04` runner, and the Windows build has no `secretstorage` (verified on the first CI run).
- [ ] The Linux binary references no glibc symbol version newer than 2.35 (checked by the workflow on the runner).
- [ ] A release with `version: 1.0.0` produces commit `Release v1.0.0` touching only `pyproject.toml` and `uv.lock`, tag `v1.0.0`, `dubilant --version` equal to `dubilant 1.0.0`, and a GitHub Release with the two archives and `SHA256SUMS` (first real release).
- [ ] A failing build leaves no commit, tag or release; an existing tag is refused; an invalid `version` is refused (workflow behavior on GitHub).
- [ ] Only the publish job has `contents: write`; every action is pinned by SHA; no repository secret other than `RELEASE_DEPLOY_KEY` is used.

### Bundled FFmpeg (ADR 005)

These replace the 1.0.0 items above about the archive contents and `src/`.

- [x] The Linux executable builds locally with FFmpeg inside, and the smoke self-test passes with an empty `PATH`.
- [x] The FFmpeg files need glibc 2.28 at most, and the archive holds the notices and license texts.
- [ ] The build, smoke self-test and glibc check pass on the Windows and `ubuntu-22.04` runners.

### Bundled Deno (ADR 006)

These add to the items above.

- [x] The Linux executable builds locally with Deno inside, and both smoke self-tests pass with an empty `PATH`.
- [x] Deno needs glibc 2.27 at most, and the archive holds the notices and license texts.
- [ ] The build, smoke self-tests and glibc check pass on the Windows and `ubuntu-22.04` runners.
- [ ] A real YouTube video lists its formats with the binary (manual check; no workflow uses live services).

## 9. Implementation Status

Implemented and verified locally on Linux (build, smoke test, packaging, version and push logic against a local bare repository). The workflows have not run on GitHub yet; items above marked unchecked are verified by the first CI run and the first release.
