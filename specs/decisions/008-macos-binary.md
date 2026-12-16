# ADR 008 — macOS Application Built with PyInstaller, with FFmpeg Compiled from Source

**Status:** Accepted (approved by the owner on 2026-12-16)
**Date:** 2026-12-15
**Related:** F005 (`specs/features/005-macos-support.md`); F002, F003, F004; ADR 004 (PyInstaller), ADR 005 (FFmpeg), ADR 006 (Deno), ADR 007 (window)
**Supersedes:** for macOS only: the onefile mode of ADR 004, its constraint "macOS, arm64 and code signing require a new feature specification" (F005 is that specification; signing stays out of scope), and the FFmpeg source and shared-library choice of ADR 005. Accepted ADRs are not rewritten.

## Context

The owner decided to bring the existing Tkinter window (F004, ADR 007) to macOS as a ready-to-open program built by GitHub Actions, without an Apple signature or notarization. A native SwiftUI application was discarded.

Facts that shape the decision:

- The project has no Mac. Only GitHub runners and the owner's testers can run the result.
- Our FFmpeg source publishes Windows and Linux builds only ([README](https://github.com/BtbN/FFmpeg-Builds)), so macOS needs another source. This is the main open decision.
- PyInstaller deprecates onefile `.app` bundles and blocks them from v7.0 ([changelog](https://pyinstaller.org/en/stable/CHANGES.html)).
- `pydantic_core` and `deno` publish separate arm64 and x86_64 wheels, no universal2.

"Verified" below means checked from Linux by reading official pages, source code or downloaded files. Nothing was run on macOS.

## Options

### 1. Architecture

| | arm64 only | arm64 + x86_64, two builds | One universal2 build |
|---|---|---|---|
| Macs covered | Apple Silicon | Apple Silicon and Intel | Same |
| Runner | `macos-15` | plus `macos-15-intel` | One of them |
| Extra work | none | one more build per CI run and one more archive | Merge every dependency by hand |
| Download size | base | base, per archive | Almost double |

Runner facts: `macos-latest` is now macOS 26 on arm64 ([#14167](https://github.com/actions/runner-images/issues/14167)), and `macos-13` is gone ([#13046](https://github.com/actions/runner-images/issues/13046)). The standard Intel labels are `macos-15-intel` and `macos-26-intel` ([runner reference](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)). All macOS 15 images are retired on 2027-11-29 ([#15456](https://github.com/actions/runner-images/issues/15456)). GitHub also announced that x86_64 macOS ends after August 2027 ([#13045](https://github.com/actions/runner-images/issues/13045)); `macos-26-intel` appeared later and its end date was not found.

### 2. Delivery format

| | onefile `.app` | onedir `.app` in a zip | onedir `.app` in a DMG | onefile terminal program + `.app` |
|---|---|---|---|---|
| Works with the next PyInstaller | No | Yes | Yes | Yes |
| Unpacks itself on every run | Yes | No | No | Terminal program only |
| FFmpeg and Deno copies | 1 | 1 | 1 | 2 |
| Extra build steps | none | `ditto` | `hdiutil` and a layout | two builds |

### 3. FFmpeg

The project needs `ffmpeg` and `ffprobe`, without GPL or nonfree parts, with the LAME (MP3) and Opus encoders.

| | A. Compile from official source in our CI | B. conda-forge LGPL packages | C. Community prebuilt binaries | D. Do not bundle |
|---|---|---|---|---|
| Who we trust | FFmpeg, LAME and Opus projects | conda-forge | One unknown person per repository | The user's Homebrew |
| Meets our needs | Yes, tested on Linux with the same sources | Yes, by its package list (not run) | **None of those checked does** | Homebrew's build is GPL, but we would not ship it |
| Pinned files | 3 | about 90 packages (arm64), 72 (x86_64) | 1 per architecture | 0 |
| Download added | about 26 MB (Linux measure) | about 96 MB / 75 MB | 20–25 MB | 0 |
| Notices to write | 3 projects | dozens | 1 to 3 projects | 0 |
| Cost for us | A build script; about 5–15 min per CI build (estimate) | Relocating and filtering libraries | Low, if one were suitable | Breaks "just open it" |

Checked for C: `OleksandrCEO/ffmpeg`, `alpha2-sh/ffmpeg-builds`, `luckyneko/ffmpeg-prebuilt` and `creer-inc/ffmpeg-macos-lgpl` have no LAME; `gordo-labs/tape-ffmpeg` has no ffprobe or Opus; the FFmpeg release in `DeclanJeon/flucto` has no libopus. evermeet.cx and Homebrew are GPL. osxexperts and martin-riedl show no clear license evidence and were not evaluated further.

Evidence for A: on 2026-12-15 the official sources were compiled on Linux x86_64 with the options in "Decision". It took 163 s on 8 cores, the binaries report LGPL 2.1 or later, link only system libraries, and pass `packaging/ffmpeg_selftest.py` (merge, MP3, M4A, Opus, FLAC, WAV).

Re-checked on 2026-12-16 by running the options of `packaging/build.py` (`macos_configure_options`) on Linux x86_64, with only the Mac-only settings removed (`--enable-securetransport`, the macOS 12.0 target) and the Intel/AMD assembly turned off (`--disable-x86asm`): LAME, Opus and FFmpeg compiled, `ffmpeg -version` shows no `--enable-gpl`, `--enable-nonfree` or `--enable-version3`, `ffmpeg -L` reports the GNU Lesser General Public License, and `libmp3lame` and `libopus` produced a valid MP3 and a valid Opus file. Without `--disable-decoder` the LAME `configure` stops at `libmpg123 not found`. Nothing was compiled on a Mac.

## Decision

1. **Architecture: arm64 first**, on the explicit label `macos-15`, never `macos-latest`. No universal2. The owner chose Apple Silicon only. The scripts use the label `macos-<arch>`, so Intel could be added later as one more matrix entry, after a new proposal.
2. **Minimum system: macOS 12**, set by the Deno binary. Python and Tk need only 11.0. Versions below the runners' are built for, but not tested.
3. **Delivery:** a onedir, windowed `dubilant.app` inside `dubilant-X.Y.Z-macos-arm64.zip`, packed with `ditto`. No DMG and no second terminal program: `dubilant.app/Contents/MacOS/dubilant` accepts the same CLI arguments.
4. **Signature:** only the ad-hoc one PyInstaller applies, which arm64 requires. The build fails if signing or its verification fails. No Apple certificate, hardened runtime or notarization.
5. **FFmpeg: option A.** Pin by SHA256 and compile in the same job, on macOS only:

   | Source | SHA256 | License |
   |---|---|---|
   | `ffmpeg-8.1.4.tar.xz` (ffmpeg.org) | `8155bdaf6640bfcec206d543a152832d1737a225eb64edf7d9e4f912f0f04bac` | LGPL-2.1-or-later as configured |
   | `lame-4.1.tar.gz` (SourceForge) | `9e429838b6f7d222c1c8b13aba22adf51a3dbb5e85ef835a1a9dc3d17967bb11` | LGPL-2.0-or-later |
   | `opus-1.6.1.tar.gz` (xiph.org) | `6ffcb593207be92584df15b32466ed64bbec99109f007c82205f0194572411a1` | BSD-3-Clause |

   The FFmpeg hash comes from a tarball whose release signature was checked (key `FCF986EA15E6E293A5644F10B4322F04D67658D8`). LAME matches Homebrew's hash and Opus matches xiph's published sum.

   FFmpeg options: `--disable-gpl --disable-nonfree --disable-version3 --disable-autodetect --enable-static --disable-shared --disable-ffplay --disable-doc --disable-debug --enable-zlib --enable-libmp3lame --enable-libopus`, plus `--enable-securetransport` (HTTPS through the system) and a macOS 12.0 deployment target. LAME is configured with `--disable-shared --enable-static --disable-frontend --disable-decoder`: LAME 4.1 stops at `configure: error: libmpg123 not found` unless the decoder is disabled, and only its encoder is needed (the GitHub macOS runners list no mpg123 either). Opus is configured with `--disable-shared --enable-static --disable-doc --disable-extra-programs`. Both are installed into a private prefix that FFmpeg reads through `pkg-config`, which the runners list as `pkgconf` (it is not part of Xcode).

   `--enable-securetransport` and the macOS 12.0 deployment target were not tested, because they exist only on macOS.
6. **Deno:** the same locked PyPI wheel as today (ADR 006), in its macOS variant.
7. **Corresponding source:** attach one archive with the three source tarballs and the build script to each GitHub release.

## Consequences

Positive:
- The friend opens one application; nothing is unpacked at each start.
- No new runtime or Python dependency, and no binary from an unknown publisher.
- FFmpeg is smaller than in the other systems (57 MB unpacked on Linux, against about 182 MB).
- Windows and Linux builds do not change.

Negative:
- The project now compiles FFmpeg, which ADR 005 rejected and F003 lists as a non-goal. Security updates mean moving three pins by hand, reviewed at each release.
- Every CI run gets slower. No cache at first (F003 FR-011); if the time hurts, propose one for pull requests only.
- macOS and the other systems use different FFmpeg builds, so a codec can exist in one and not in another. Without dav1d, AV1 video can be copied and merged but not decoded in software.
- The project becomes the builder and distributor of an LGPL program, hence the source archive. This is not legal advice.
- The first opening needs several steps (F005 FR-004). Since macOS 15, right click → Open no longer works.
- PyInstaller replaces Deno's developer signature with an ad-hoc one. Deno should still run; the self-test must prove it.
- `macos-15` must be replaced before 2027-11-29.
- The macOS tests and the build both run on `macos-15` (arm64). `macos-26` was removed by the owner on 2026-12-16 after three CI runs in which GitHub did not give a machine, and a fallback job did not work (the cancelled job turned the reusable `Checks` workflow red and skipped `Binaries`). macOS 26 is not tested by CI; it is still covered by "macOS 12 or later", unverified. GitHub announced the `macos-15` image deprecation from 2027-08-02.

## Constraints

- FFmpeg sources are pinned by exact name and SHA256, checked before extraction, and never committed, nor are the binaries.
- The compiled programs may link only to `/usr/lib` and `/System/Library`.
- No step asks the user to disable Gatekeeper for the whole system.
- `packaging/` may know about PyInstaller and macOS; the rules of ADR 005 for `src/` stay.

## Required updates

- ADR 004, 005 and 006: a status note pointing here, for macOS only.
- F003, F004, `specs/ARCHITECTURE.md`, `PLAN.md` and `README.md`: as listed in F005 §9.
