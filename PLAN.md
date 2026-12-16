# Development Plan — dubilant

**Version:** 0.1.0  
**Status:** In Progress  
**Current phase:** Phase 09 — Documentation and Release

## 1. Objective

Implement a reliable universal video downloader CLI using Python and yt-dlp.

This plan tracks implementation progress. Product requirements are defined in `specs/features/`.

## 2. Development Rules

- Implement one phase at a time.
- Follow approved feature specifications.
- Respect `specs/ARCHITECTURE.md`.
- Keep tasks small and independently testable.
- Do not implement unapproved features.
- Update task status after verification.
- Do not mark work complete without executing the relevant quality checks.

## 3. Roadmap

| Phase | Description | Status |
|---|---|---|
| 01 | Project Bootstrap | Complete |
| 02 | Domain Foundation | Complete |
| 03 | Application Layer | Complete |
| 04 | yt-dlp Integration | Complete |
| 05 | Media Inspection | Complete |
| 06 | Download Implementation | Complete |
| 07 | CLI Integration | Complete |
| 08 | Quality Assurance | Complete |
| 09 | Documentation and Release | Pending |
| 10 | Optional Browser Cookie Authentication (F002) | Complete |

## 4. Implementation Phases

### Phase 01 — Project Bootstrap

Objective: Establish the project and development environment.

Tasks:

- [x] Initialize project with uv.
- [x] Configure Python version (3.13+).
- [x] Configure pyproject.toml.
- [x] Configure Ruff.
- [x] Configure Pyrefly.
- [x] Configure pytest.
- [x] Add Typer and Pydantic.
- [x] Add yt-dlp dependency.
- [x] Create the minimal source package and CLI entry point.
- [x] Update AGENTS.md.
- [x] Update README.md.
- [x] Verify development commands.

Acceptance criteria:

- Project installs successfully through uv.
- Lockfile is generated.
- All development tools execute successfully.
- Application entry point is available.

### Phase 02 — Domain Foundation

Objective: Define application concepts independently of yt-dlp.

Tasks:

- [x] Define DownloadRequest.
- [x] Define MediaInfo.
- [x] Define MediaFormat.
- [x] Define DownloadResult.
- [x] Define DownloadStatus.
- [x] Define domain exceptions.
- [x] Add domain unit tests.

Acceptance criteria:

- Domain contains no yt-dlp dependencies.
- Domain models have explicit types.
- Domain invariants are tested.

### Phase 03 — Application Layer

Objective: Define use cases and infrastructure contracts.

Tasks:

- [x] Define VideoDownloader port.
- [x] Define progress reporting contract.
- [x] Implement InspectMedia use case.
- [x] Implement ListFormats use case.
- [x] Implement DownloadVideo use case.
- [x] Add application unit tests.

Acceptance criteria:

- Application depends only on domain and its own abstractions.
- Use cases are independently testable.
- Infrastructure implementations are replaceable.

### Phase 04 — yt-dlp Integration

Objective: Encapsulate the external download engine.

Tasks:

- [x] Create yt-dlp adapter.
- [x] Implement metadata extraction.
- [x] Implement format extraction.
- [x] Implement download execution.
- [x] Implement progress normalization.
- [x] Implement error translation.
- [x] Add deterministic adapter tests.

Acceptance criteria:

- Raw yt-dlp objects do not leave the adapter.
- Adapter implements VideoDownloader.
- Engine errors are translated consistently.

### Phase 05 — Media Inspection

Objective: Provide media inspection functionality.

Tasks:

- [x] Implement URL inspection flow.
- [x] Normalize media metadata.
- [x] Normalize available formats.
- [x] Implement inspection result presentation.
- [x] Implement format listing.
- [x] Add tests.

Acceptance criteria:

- User can inspect a supported URL.
- Available formats are presented consistently.
- Invalid and unsupported URLs produce understandable errors.

### Phase 06 — Download Implementation

Objective: Implement the complete download workflow.

Tasks:

- [x] Implement automatic format selection.
- [x] Implement quality selection.
- [x] Implement audio-only mode.
- [x] Implement output directory selection.
- [x] Implement filename handling.
- [x] Implement progress reporting.
- [x] Implement FFmpeg detection.
- [x] Add deterministic download tests.

Acceptance criteria:

- User can download authorized media.
- Output is saved to the requested location.
- Progress is displayed.
- Operational failures are reported clearly.

### Phase 07 — CLI Integration

Objective: Expose all MVP capabilities through Typer.

Tasks:

- [x] Implement CLI entry point.
- [x] Implement download command.
- [x] Implement inspect command.
- [x] Implement formats command.
- [x] Implement version command.
- [x] Implement help documentation.
- [x] Implement exit code handling.
- [x] Add CLI tests.

Acceptance criteria:

- Commands match the approved feature specification.
- CLI contains no business logic.
- Error messages are consistent.
- Exit codes are predictable.

### Phase 08 — Quality Assurance

Objective: Verify system quality.

Tasks:

- [x] Run all unit tests.
- [x] Run all deterministic adapter tests.
- [x] Run CLI tests.
- [x] Run Ruff checks.
- [x] Run Ruff formatting verification.
- [x] Run Pyrefly checks.
- [x] Review architectural boundaries.
- [x] Review security constraints.
- [x] Review error handling.

Acceptance criteria:

All quality checks pass without unexplained suppressions.

### Phase 09 — Documentation and Release

Objective: Prepare the first usable release.

Tasks:

- [ ] Document installation.
- [ ] Document supported commands.
- [ ] Document usage examples.
- [ ] Document external dependencies.
- [ ] Document supported operations and limitations.
- [ ] Review project specifications.
- [ ] Prepare initial release.

Binary distribution and release (F003, ADR 004):

- [x] Approve and record `specs/features/003-binary-distribution.md` and ADR 004.
- [x] Add the `build` dependency group (PyInstaller) and a test that keeps it out of the default environment.
- [x] Add `packaging/` entry point and build/smoke/package script; build, smoke-test and package the Linux binary locally, including `secretstorage`.
- [x] Write `ci.yml`, `checks.yml`, `build-binaries.yml`, `release.yml` and Dependabot config for actions; validate YAML and exercise the version, commit, tag and atomic-push logic locally.
- [x] Document binary installation and the release process (including deploy key setup) in the README.
- [x] Obtain independent QA and code review of the distribution changes.
- [x] Run CI on GitHub: tests on Ubuntu and Windows, lint/types, and the Linux (`ubuntu-22.04`) and Windows binary builds with smoke tests.
- [ ] Configure the `RELEASE_DEPLOY_KEY` deploy key and its bypass on `main` (repository owner); confirm the bypass option exists on github.com.
- [ ] Publish the first release `1.0.0` through the Release workflow with `version: 1.0.0`.

Next tasks (deferred; not started, to be done after the items above):

- [ ] Add a source-code install channel without PyPI (`uv tool install git+https://github.com/JohnathanBarb/dubilant@vX.Y.Z`, local `uv tool install .`, optional `browser-cookies` extra on Linux): a README section and a line in F003 recording the channel. No source or architecture change. Note: this path resolves dependencies from the `pyproject.toml` ranges, not from `uv.lock`.
- Decision (user): continue with the standalone binary; source install, if added, only complements it.
- [ ] Obtain independent QA and code review of the `glibc` subcommand in `packaging/build.py` (written after the F003 approvals).

Acceptance criteria:

A user can install, understand and operate dubilant using the README.

### Phase 10 — Optional Browser Cookie Authentication (F002)

Objective: Let users explicitly opt into yt-dlp browser-cookie extraction and inspect browser availability without reading cookie data.

Tasks:

- [x] Record the approved scope in `specs/features/002-browser-cookie-authentication.md`.
- [x] Pass the application-owned browser cookie configuration through the composition root.
- [x] Add `--cookies-from-browser` to inspect, formats, and download, with no default authentication.
- [x] Add `dubilant browsers` with non-invasive executable/profile detection.
- [x] Add the Linux-only `browser-cookies` extra and update the lock.
- [x] Add deterministic tests for configuration, detection, dependency markers, and sanitized failures.
- [x] Update README usage and limitations.
- [x] Pass pytest, Ruff, Pyrefly, and `uv sync --locked`.
- [x] Obtain independent QA and code review; fix any findings.

Acceptance criteria:

- Cookies are used only when the command option is supplied.
- Browser detection never opens cookie databases or accesses Keyring.
- The engine remains responsible for extraction and decryption.
- No Netscape cookie-file option or authentication bypass is implemented.

## 5. Future Roadmap

These features are not part of the initial MVP.

### V0.2 — Advanced Downloads

- Playlist downloads.
- Subtitle downloads.
- Thumbnail extraction.
- Additional post-processing options.
- Configuration file.
- Download history.

### V0.3 — Batch and Automation

- Batch downloads.
- YAML-based download queues.
- Download profiles.
- Resume and retry controls.
- Controlled parallel downloads.
- Optional TUI.

Each feature requires an approved specification before implementation.

## 6. Current Focus

Current phase: Phase 09 — Documentation and Release.

Current task: Complete Phase 09: validate the binary distribution workflows on GitHub, configure the release deploy key, and publish release 1.0.0.

Blockers: None.

In progress after 1.0.0:

- [x] Bundle FFmpeg inside both standalone executables (ADR 005). QA and code review approved with minor findings, which were fixed. Linux (`ubuntu-22.04`) and Windows runner builds and smoke tests pass (CI run for `852d7ad`).
- [ ] Load only the Reddit and YouTube extractors (F001 FR-009), with a small resolver for Reddit short and share links (exception approved by the owner). Done and tested on Linux; real short links not yet tried.
- [ ] Bundle Deno and the yt-dlp solver scripts inside both standalone executables (ADR 006). QA and code review approved with minor findings, fixed (141 tests, local Linux build, glibc and smoke pass). Linux (`ubuntu-22.04`) and Windows runner builds and smoke tests pass (CI run for `852d7ad`). Pending a real YouTube test.
- [ ] Follow-up: the executable still loads yt-dlp plugins from a `yt-dlp-plugins` folder next to it or in the user's configuration (found by QA; older than this work).
- [ ] Desktop window with Tkinter (F004, ADR 007), approved by the owner. Implemented. QA approved it for Linux with minor findings (285 tests with a virtual display, local Linux build, glibc and smoke pass). The first code review approved it with minor findings, which were then fixed, and a second review of the later changes approved it. The owner accepted the remaining minor limitations: a truncated file can pass as success when FFmpeg performs the download or the server sends no size, leftover partial files must be deleted by hand, and the progress text can stay on screen after a failure. Window tests, both binary builds and their smoke tests pass on the Linux and Windows CI runners (CI run for `496966d`). Pending the manual checks of F004 §10.
- [ ] macOS Apple Silicon (F005, ADR 008), approved by the owner on 2026-12-16: window adjustments, FFmpeg compiled from source, `dubilant.app` build, smoke test, zip, workflows (tests and build on `macos-15`, arm64; no `macos-26`, removed by the owner on 2026-12-16; `macos-15` image deprecation announced from 2027-08-02), Justfile and documents. Implemented and checked on Linux only (343 tests with a virtual display, 303 passed and 40 skipped without one, Ruff, Pyrefly). **Not verified:** everything that runs only on macOS (CI jobs, FFmpeg compilation, `.app` build and signing, `ditto`, the smoke test, the window) and the manual checklist on a real Mac (F005 §11). Mark this done only after the first green macOS CI run and the manual check.

## 7. Completion Criteria

The MVP is complete when:

- All approved MVP requirements are implemented.
- All quality gates pass.
- Documentation is available.
- The CLI supports the complete inspection and download workflows.
- Architecture boundaries are respected.
