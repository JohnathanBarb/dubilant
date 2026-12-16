# ADR 005 — Bundle FFmpeg Inside the Standalone Binaries

**Status:** Accepted for Linux and Windows. macOS uses an FFmpeg compiled from source instead; see [ADR 008](008-macos-binary.md).
**Date:** 2026-12-12
**Supersedes:** two points of ADR 004: "Do not bundle FFmpeg" and the constraint "Nothing under `src/` may depend on PyInstaller or on being frozen". The rest of ADR 004 stays in force.

## Context

The binaries are meant for people who are not technical. With ADR 004 they still had to install FFmpeg and put it on `PATH` to get audio only, or video and audio merged. The owner asked for FFmpeg inside the application, on both platforms, not merely next to it in the archive.

## Decision

- Put `ffmpeg`, `ffprobe` and their libraries inside the onefile executable, under `ffmpeg/`, on Linux x86_64 and Windows x86_64.
- Use LGPL builds only (never GPL or nonfree), from BtbN/FFmpeg-Builds, release branch 8.1. `packaging/ffmpeg.toml` pins the tag, the exact file names and their SHA256. `packaging/build.py fetch-ffmpeg` downloads them, and the build verifies the hash again before extracting anything.
- Use the shared-library builds: about 182 MB unpacked on Linux instead of about 284 MB for the static ones.
- PyInstaller also collects each FFmpeg library a second time at the top level. The build generates a spec file and removes those copies, and `libmvec`, which belongs to the glibc of the user's machine.
- When frozen, the program prefers its own FFmpeg over the one on `PATH` and passes its directory to yt-dlp (`ffmpeg_location`). This is the only code under `src/` that knows about being frozen. Python installations behave as before, and the CLI gains no command or option.
- The smoke test runs an offline self-test inside the executable, with an empty `PATH`, selected by the internal variable `_DUBILANT_PACKAGING_SELFTEST` and only when there are no arguments. It is not a CLI interface. The code ships in every binary and lets yt-dlp read `file:` URLs while the self-test runs; setting an environment variable already requires control of the user's session, so this is accepted. It uses the yt-dlp adapter with synthetic local media and is treated as a dedicated integration test of that adapter.
- Ship `THIRD_PARTY_NOTICES.md` and the LGPL and GPL texts in each archive.

Alternatives considered and rejected: FFmpeg as separate files in the archive (not what was asked), download on first use (needs network and trust at run time), static builds (larger), GPL builds (would impose GPL terms on the distribution), a minimal FFmpeg built by the project (smallest result, but a build pipeline to maintain; the option to revisit if size becomes a problem).

## Consequences

Measured on Linux x86_64 with Python 3.13, before and after:

| Measure | Before | After |
|---|---|---|
| Executable | 31.5 MB | 107.8 MB |
| Release archive | 31.2 MB | 107.3 MB |
| Unpacked into the temporary directory on every run | 68 MB | 250 MB |
| `dubilant --version`, median of 10 runs | 0.53 s | 1.22 s |

The timings come from one machine with the temporary directory in memory. Windows was not measured and is likely slower, especially with antivirus scanning.

Positive:
- Audio extraction and merging work with nothing else to install.

Negative:
- Larger download, slower start and more temporary space on every run, including commands that never use FFmpeg. A killed process can leave its unpacked files behind.
- The pinned FFmpeg does not receive fixes on its own, and Dependabot does not track it: review the pin at every release.
- BtbN keeps the last build of each month for two years and deletes daily builds after 14 days. The pinned month-end build should disappear around November 2028; the build then fails at the download until the pin is moved or the two archives are mirrored.
- The project now redistributes FFmpeg under the LGPL v3. The notices link to the FFmpeg source of the exact version and to the BtbN build scripts; the sources of the libraries compiled into FFmpeg are only referenced through those scripts. This is not legal advice.

## Constraints

- Only LGPL builds, pinned by exact name and SHA256, never `latest`.
- FFmpeg binaries are never committed to the repository.
- Under `src/`, only FFmpeg discovery may look at whether the program is frozen. Nothing there depends on PyInstaller as a package.
