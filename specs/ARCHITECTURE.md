# Architecture — dubilant

**Status:** Proposed  
**Version:** 1.0.0

## 1. Purpose

This document defines the technical architecture of dubilant.

The application is a command-line tool for downloading videos from a broad range of supported platforms.

The architecture must provide a consistent user experience while keeping the download engine replaceable.

## 2. Architectural Principles

- Separation of concerns.
- Dependency inversion.
- Explicit application boundaries.
- Replaceable infrastructure.
- Strong typing.
- Testability.
- Minimal complexity.
- No unnecessary abstractions.

The project follows a lightweight Clean Architecture approach.

## 3. System Boundaries

The system is responsible for:

- Accepting user download requests.
- Validating download options.
- Inspecting media information.
- Selecting compatible formats.
- Orchestrating downloads.
- Reporting progress.
- Reporting errors.
- Returning structured operation results.

The system delegates media extraction and downloading to an external engine.

The system does not implement its own platform extractors. The one exception is a small resolver inside the yt-dlp adapter that turns Reddit short links into post addresses and extracts nothing (F001 FR-009).

## 4. Layers

### 4.1 Domain

Contains the core concepts and business rules.

Responsibilities:

- Download request representation.
- Media information representation.
- Format representation.
- Download status.
- Domain exceptions.
- Validation of domain invariants.

Constraints:

- No dependency on Typer.
- No dependency on yt-dlp.
- No filesystem operations.
- No subprocess execution.
- No knowledge of external engine options.

### 4.2 Application

Contains use cases and orchestration.

Initial use cases:

- InspectMedia.
- DownloadVideo.
- ListFormats.

Responsibilities:

- Validate application requests.
- Coordinate domain objects.
- Invoke infrastructure through ports.
- Translate infrastructure failures into application-level errors.
- Produce structured results.

Application must not depend on concrete infrastructure implementations.

### 4.3 Infrastructure

Contains external integrations.

#### Downloaders

The downloader adapter encapsulates yt-dlp.

Responsibilities:

- Extract media information.
- Retrieve available formats.
- Execute downloads.
- Receive progress information.
- Translate engine errors.
- Normalize engine results.

The yt-dlp adapter must not expose raw yt-dlp objects to other layers.

#### Media

Contains FFmpeg-related integration.

Responsibilities:

- Verify FFmpeg availability.
- Support media post-processing when required.
- Report missing executable errors.

#### System

Contains operating-system integrations.

Responsibilities:

- Filesystem interaction.
- Output directory management.
- Path validation.
- External executable discovery.

### 4.4 Presentation

Contains CLI commands implemented using Typer, and the desktop window built with Tkinter (see ADR 007 and `specs/features/004-graphical-interface.md`).

Initial commands:

- `download`
- `inspect`
- `formats`
- `version`

The `gui` command opens the window, which lives in `presentation/gui/` and calls the same use cases as the CLI, through `presentation/bootstrap.py`. `tkinter` is imported only there, and only when the window is started. Each use case of the window runs on one background thread at a time; only the Tk thread touches widgets.

Responsibilities:

- Parse command arguments.
- Build application requests.
- Invoke use cases.
- Display progress.
- Format results and errors.
- Return appropriate exit codes.

The presentation layer must not implement download logic.

## 5. Application Ports

The application defines interfaces for infrastructure integrations.

Initial port:

### VideoDownloader

Responsibilities:

- Inspect a media URL.
- List available formats.
- Download media.
- Report download progress.
- Stop a download when the caller asks for it (cancellation, ADR 007).

The port must use application-owned request and result types.

It must not expose yt-dlp-specific types or options.

A future implementation could replace yt-dlp without changing application use cases.

## 6. Data Flow

### Inspection

1. User provides a URL.
2. CLI creates an inspection request.
3. Application invokes VideoDownloader.
4. Infrastructure extracts metadata.
5. Adapter normalizes the result.
6. CLI presents media information.

### Download

1. User provides URL and download options.
2. CLI validates and creates a request.
3. Application invokes the download use case.
4. Use case calls VideoDownloader.
5. Infrastructure executes the download.
6. Progress events are delivered to the presentation layer.
7. The result is normalized and presented.

## 7. Error Handling

Errors must be represented consistently.

Initial categories:

- Invalid URL.
- Unsupported platform.
- Media unavailable.
- Authentication required.
- Format unavailable.
- Network failure.
- Permission denied.
- Insufficient storage.
- Missing external dependency.
- Download failure.
- Cancelled by the user.

Infrastructure-specific exceptions must not leak into the CLI.

The application must distinguish expected operational failures from unexpected programming errors.

## 8. Configuration

Configuration must be explicit and validated with Pydantic.

Initial configuration concerns:

- Default output directory.
- Default format selection.
- Default quality preference.
- Engine options.
- Progress display preferences.

Configuration files, environment variables, and command-line options may be introduced incrementally.

CLI arguments must take precedence over configuration defaults.

## 9. External Dependencies

### yt-dlp

Primary extraction and download engine.

Must be encapsulated behind an application-defined port.

The project must pin and manage its Python dependencies using uv and its lockfile. The adapter loads only the Reddit and YouTube extractors, never the generic one (F001 FR-009).

### Deno

JavaScript runtime that yt-dlp uses, with the scripts of `yt-dlp-ejs`, to solve YouTube challenges. Python installations use a Deno installed by the user; the standalone executables include their own (see ADR 006). The program downloads no code at run time.

### FFmpeg

External executable for operations requiring media processing or merging. It is optional for Python installations and included in the standalone executables.

The application must detect its availability and provide actionable errors.

### Distribution

The project is also distributed as standalone programs for Linux x86_64, Windows x86_64 and macOS Apple Silicon (`dubilant.app`, with an FFmpeg compiled from source in CI; see ADR 008 and `specs/features/005-macos-support.md`), built with PyInstaller from the locked dependencies and published through GitHub Releases (see ADR 004 and `specs/features/003-binary-distribution.md`). PyInstaller is a build-only dependency used by files under `packaging/` and `.github/`; it is not part of the application layers, and nothing in the domain, application, infrastructure or presentation layers imports it. The executables carry a pinned LGPL build of FFmpeg (see ADR 005) and Deno with the solver scripts (see ADR 006). Only `infrastructure/system/bundle.py` checks whether the program is frozen: the program then prefers the bundled FFmpeg and Deno, and the yt-dlp adapter passes their locations to the engine. Python installations use the FFmpeg and Deno installed on the machine.

## 10. Testing Strategy

### Unit tests

- Domain validation.
- Application use cases.
- Error translation.
- Format selection logic.

### Integration tests

- yt-dlp adapter.
- Metadata normalization.
- Filesystem behavior.
- FFmpeg availability detection.

### End-to-end tests

- CLI argument parsing.
- Complete inspection flow.
- Complete download flow.

Automated tests must not depend on unauthorized content or unstable third-party services.

Mocked engine tests must cover deterministic behavior. Live integration tests, if maintained, must be explicitly separated from the default test suite.

## 11. Security and Legal Constraints

- Only support downloads that the user is authorized to perform.
- Do not implement DRM circumvention.
- Do not bypass authentication or access restrictions.
- Do not store credentials in logs.
- Do not execute user-supplied shell commands.
- Validate filesystem paths.
- Use safe subprocess invocation.
- Treat external metadata and filenames as untrusted input.

## 12. Extensibility

The architecture should allow:

- Replacing the download engine.
- Adding new download options.
- Adding alternative output formats.
- Supporting playlists.
- Supporting batch downloads.
- Adding configuration profiles.

These capabilities must be introduced only through approved feature specifications.

## 13. Architectural Constraints

- No direct yt-dlp imports outside its adapter implementation and dedicated integration tests.
- No direct CLI framework imports outside presentation.
- No filesystem access in domain or application.
- No business logic in CLI commands.
- No raw engine objects in public application interfaces.
- No new architectural abstractions without a concrete requirement.