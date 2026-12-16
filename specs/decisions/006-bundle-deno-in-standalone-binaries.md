# ADR 006 — Bundle Deno and the YouTube Solver Scripts Inside the Standalone Binaries

**Status:** Accepted. Also applies to macOS; the Deno of the macOS application comes from the locked wheel (see [ADR 008](008-macos-binary.md)).
**Date:** 2026-12-12
**Supersedes:** one constraint of ADR 005: "Under `src/`, only FFmpeg discovery may look at whether the program is frozen". The rest of ADR 005 stays in force.

## Context

yt-dlp needs a JavaScript runtime and the solver scripts of the `yt-dlp-ejs` project to solve the challenges of YouTube; without them YouTube formats are missing. The binaries are meant for people who are not technical, and the owner asked for Deno to be part of the application.

## Decision

- Depend at run time on `yt-dlp-ejs`, at exactly the version the locked yt-dlp requires. A test fails if the two drift.
- Put the Deno executable inside the onefile executable, under `deno/`, on Linux x86_64 and Windows x86_64.
- Take Deno from the official `deno` wheel on PyPI (published by the Deno authors, MIT), in the `build` dependency group only, at the version yt-dlp pins (`pin-deno`). `uv.lock` pins its hashes. The build refuses a Deno that does not report the locked version.
- When frozen, the yt-dlp adapter always passes the path of the bundled Deno through `js_runtimes`, even if the file is missing, so that no Deno found on `PATH` or in the current directory can take its place. Python installations keep the default of yt-dlp.
- `remote_components` stays disabled: the program downloads no code at run time.
- The smoke test runs a second offline self-test inside the executable, with an empty `PATH`: yt-dlp accepts the bundled Deno, the solver scripts have the hashes yt-dlp expects, and they run on a tiny stand-in for the player script of YouTube.
- Only `infrastructure/system/bundle.py` looks at whether the program is frozen.
- Ship the license texts of Deno, V8, ICU, the TypeScript compiler and yt-dlp-ejs (with astring and meriyah) in each archive.

Alternatives considered and rejected: asking the user to install Deno (not what was asked), downloading Deno or the scripts on first use (needs network and trust at run time), another runtime such as Node or QuickJS (not the default of yt-dlp).

## Consequences

Measured on Linux x86_64 with Python 3.13, before and after:

| Measure | Before | After |
|---|---|---|
| Executable | 107.8 MB | 149.7 MB |
| Release archive | 107.3 MB | 149.0 MB |
| Unpacked into the temporary directory on every run | 250 MB | 346 MB |
| `dubilant --version`, median of 10 runs | 1.19 s | 1.53 to 1.57 s |

The timings come from one machine with the temporary directory in memory. Windows was not measured and is likely slower, especially with antivirus scanning.

Positive:
- YouTube challenges can be solved with nothing else to install.

Negative:
- Larger download, slower start and more temporary space on every run, including commands and Reddit links that never use Deno.
- Deno runs JavaScript that comes from YouTube. yt-dlp runs it without any Deno permission and without network or module loading, so the protection rests on the sandbox of Deno.
- Deno writes a small cache in its usual directory (`DENO_DIR`, by default in the home directory of the user).
- The pinned Deno receives fixes only when it moves together with yt-dlp.
- Deno is linked with many Rust libraries. The notices do not name each of them; a full inventory is a follow-up. This is not legal advice.

## Constraints

- The versions of Deno and `yt-dlp-ejs` follow the locked yt-dlp.
- A source install ignores `uv.lock` and can get a newer yt-dlp that expects another `yt-dlp-ejs` version; YouTube formats would then be missing until the pin is updated. The binaries are not affected.
- No remote components, and no lookup of the bundled Deno through `PATH` or the current directory.
