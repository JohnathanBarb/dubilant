# ADR 004 — Distribute Standalone Binaries with PyInstaller

**Status:** Accepted, partially superseded for macOS by [ADR 008](008-macos-binary.md) (onedir `.app`; Apple signing stays out of scope), and partially superseded by [ADR 005](005-bundle-ffmpeg-in-standalone-binaries.md) (FFmpeg is now bundled, and FFmpeg discovery under `src/` looks at whether the program is frozen)
**Date:** 2026-12-12

## Context

Users should be able to run `dubilant` on Linux and Windows without installing Python or uv. The project needs a repeatable build, a CI pipeline and a controlled way to publish new versions. The yt-dlp engine ships an official PyInstaller hook, and a prototype built a working Linux executable of about 32 MB in under 20 seconds.

## Decision

- Build single-file executables with PyInstaller, declared only in a `build` dependency group.
- Build natively on Linux x86_64 (`ubuntu-22.04`, glibc 2.35) and Windows x86_64, with Python 3.13.
- Do not bundle FFmpeg; it stays an external executable on `PATH`.
- Include `secretstorage` in the Linux binary only; F002 behavior does not change.
- Publish GitHub Releases containing the two archives and `SHA256SUMS`, created by a manual workflow that bumps the version in `pyproject.toml` (the single source of the version), commits, tags and publishes only after all gates and smoke tests pass.
- Push the release commit and tag with a deploy key that is allowed to bypass the protection of `main`; use the default `GITHUB_TOKEN` with minimal permissions for everything else.

Alternatives considered and rejected: Nuitka (compiles more than a thousand extractor modules, needs MSVC on Windows, no official yt-dlp hook), cx_Freeze and PyInstaller onedir (no single file; onedir remains the fallback if antivirus products block onefile), shiv/zipapp (requires Python), tag-triggered releases (more manual steps) and commit-message-driven tools such as python-semantic-release (new dependency and commit convention).

## Consequences

Positive:
- Users run one file with no Python installation.
- Releases are reproducible from the lock file and verified by smoke tests before publication.
- No change to application layers or runtime dependencies.

Negative:
- The bundled yt-dlp is frozen; a site change requires a new release.
- Unsigned Windows executables trigger SmartScreen, and some antivirus products flag PyInstaller onefile binaries.
- The Linux binary needs glibc 2.35 or newer, and onefile extraction needs an executable temporary directory (`TMPDIR`).
- The test suite and binary have never run on Windows before the first CI run.
- A long-lived deploy key with write access exists as a repository secret.

## Constraints

- PyInstaller must not become a runtime dependency or enter the default environment.
- Nothing under `src/` may depend on PyInstaller or on being frozen.
- Workflows must not run live downloads or use accounts or cookies.
- Code signing, and arm64 on Linux and Windows, require a new feature specification. macOS Apple Silicon is specified in F005 and [ADR 008](008-macos-binary.md); Apple signing and notarization stay out of scope.
