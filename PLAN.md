# Development Plan — dubilant

**Version:** 0.1.0  
**Status:** In Progress  
**Current phase:** Phase 02 — Domain Foundation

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
| 02 | Domain Foundation | Pending |
| 03 | Application Layer | Pending |
| 04 | yt-dlp Integration | Pending |
| 05 | Media Inspection | Pending |
| 06 | Download Implementation | Pending |
| 07 | CLI Integration | Pending |
| 08 | Quality Assurance | Pending |
| 09 | Documentation and Release | Pending |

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

- [ ] Define DownloadRequest.
- [ ] Define MediaInfo.
- [ ] Define MediaFormat.
- [ ] Define DownloadResult.
- [ ] Define DownloadStatus.
- [ ] Define domain exceptions.
- [ ] Add domain unit tests.

Acceptance criteria:

- Domain contains no yt-dlp dependencies.
- Domain models have explicit types.
- Domain invariants are tested.

### Phase 03 — Application Layer

Objective: Define use cases and infrastructure contracts.

Tasks:

- [ ] Define VideoDownloader port.
- [ ] Define progress reporting contract.
- [ ] Implement InspectMedia use case.
- [ ] Implement ListFormats use case.
- [ ] Implement DownloadVideo use case.
- [ ] Add application unit tests.

Acceptance criteria:

- Application depends only on domain and its own abstractions.
- Use cases are independently testable.
- Infrastructure implementations are replaceable.

### Phase 04 — yt-dlp Integration

Objective: Encapsulate the external download engine.

Tasks:

- [ ] Create yt-dlp adapter.
- [ ] Implement metadata extraction.
- [ ] Implement format extraction.
- [ ] Implement download execution.
- [ ] Implement progress normalization.
- [ ] Implement error translation.
- [ ] Add adapter integration tests.

Acceptance criteria:

- Raw yt-dlp objects do not leave the adapter.
- Adapter implements VideoDownloader.
- Engine errors are translated consistently.

### Phase 05 — Media Inspection

Objective: Provide media inspection functionality.

Tasks:

- [ ] Implement URL inspection flow.
- [ ] Normalize media metadata.
- [ ] Normalize available formats.
- [ ] Implement inspection result presentation.
- [ ] Implement format listing.
- [ ] Add tests.

Acceptance criteria:

- User can inspect a supported URL.
- Available formats are presented consistently.
- Invalid and unsupported URLs produce understandable errors.

### Phase 06 — Download Implementation

Objective: Implement the complete download workflow.

Tasks:

- [ ] Implement automatic format selection.
- [ ] Implement quality selection.
- [ ] Implement audio-only mode.
- [ ] Implement output directory selection.
- [ ] Implement filename handling.
- [ ] Implement progress reporting.
- [ ] Implement FFmpeg detection.
- [ ] Add download integration tests.

Acceptance criteria:

- User can download authorized media.
- Output is saved to the requested location.
- Progress is displayed.
- Operational failures are reported clearly.

### Phase 07 — CLI Integration

Objective: Expose all MVP capabilities through Typer.

Tasks:

- [ ] Implement CLI entry point.
- [ ] Implement download command.
- [ ] Implement inspect command.
- [ ] Implement formats command.
- [ ] Implement version command.
- [ ] Implement help documentation.
- [ ] Implement exit code handling.
- [ ] Add CLI tests.

Acceptance criteria:

- Commands match the approved feature specification.
- CLI contains no business logic.
- Error messages are consistent.
- Exit codes are predictable.

### Phase 08 — Quality Assurance

Objective: Verify system quality.

Tasks:

- [ ] Run all unit tests.
- [ ] Run all integration tests.
- [ ] Run CLI tests.
- [ ] Run Ruff checks.
- [ ] Run Ruff formatting verification.
- [ ] Run Pyrefly checks.
- [ ] Review architectural boundaries.
- [ ] Review security constraints.
- [ ] Review error handling.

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

Acceptance criteria:

A user can install, understand and operate dubilant using the README.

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

Current phase: Phase 02 — Domain Foundation.

Current task: Define domain concepts only after the relevant feature specification is approved.

Blockers: F001 remains Draft; product implementation is not authorized yet.

## 7. Completion Criteria

The MVP is complete when:

- All approved MVP requirements are implemented.
- All quality gates pass.
- Documentation is available.
- The CLI supports the complete inspection and download workflows.
- Architecture boundaries are respected.
