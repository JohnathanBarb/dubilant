# Third-party notices

The standalone `dubilant` programs include FFmpeg (`ffmpeg` and `ffprobe`), the Deno
JavaScript runtime and the yt-dlp-ejs solver scripts. dubilant runs FFmpeg and Deno as
separate programs; it does not link to them.

The Linux and Windows programs use the FFmpeg described under "FFmpeg" and "Binaries used".
The macOS application (`dubilant.app`) uses a different FFmpeg, compiled by this project
from source: see "FFmpeg for macOS". Deno and yt-dlp-ejs are the same on all systems.

## FFmpeg

- Project: <https://ffmpeg.org>
- Version: `n8.1.3-1018-g945159fc5b` (release branch 8.1)
- License: GNU Lesser General Public License, version 3 or later (LGPL build: configured
  with `--enable-version3`, without `--enable-gpl` and without `--enable-nonfree`).
- License texts: `licenses/LGPL-3.0.txt`, which builds on `licenses/GPL-3.0.txt`.
- Source code of this exact version:
  <https://github.com/FFmpeg/FFmpeg/tree/945159fc5ba05803b630b64bfe62ace6d50b85ad>
- Build scripts and configuration, which also name the sources of the libraries compiled
  into FFmpeg:
  <https://github.com/BtbN/FFmpeg-Builds/tree/c749f2e6531ef8ff4b83c5babe7af739d5243aa6>

## Binaries used

Downloaded unmodified from
<https://github.com/BtbN/FFmpeg-Builds/releases/tag/autobuild-2026-11-30-12-45>.

| Platform | Archive | SHA256 |
|---|---|---|
| Linux x86_64 | `ffmpeg-n8.1.3-1018-g945159fc5b-linux64-lgpl-shared-8.1.tar.xz` | `179ac9ed630bb93420b17fd21a4c790cf32e10e6a171ea40decff096d103f727` |
| Windows x86_64 | `ffmpeg-n8.1.3-1018-g945159fc5b-win64-lgpl-shared-8.1.zip` | `ee25bbe9f737686b2184ff119cada3f3db3371e73d9a5839c63feaee84537d4e` |

## Replacing the FFmpeg libraries (Linux and Windows)

FFmpeg is linked as shared libraries. To use a modified version, rebuild the executable
from the dubilant sources with a different archive pinned in `packaging/ffmpeg.toml`, or run
dubilant from source, where it uses the FFmpeg available on `PATH`.

## FFmpeg for macOS

The `dubilant.app` application for macOS (Apple Silicon) does not use the archives above.
Its `ffmpeg` and `ffprobe` are compiled in this project's GitHub Actions from the official
source code below, with no change to the source, using the options in `packaging/build.py`
(`macos_configure_options`).

- Project: <https://ffmpeg.org>
- Version: FFmpeg 8.1.4
- License: GNU Lesser General Public License, version 2.1 or later (configured with
  `--disable-gpl`, `--disable-nonfree` and `--disable-version3`; the build fails if the
  finished program says otherwise).
- License text: `licenses/LGPL-2.1.txt`.
- The programs are linked statically with the two libraries below and use only macOS
  system libraries and frameworks (HTTPS goes through the system's Secure Transport).

| Source | License | SHA256 |
|---|---|---|
| `ffmpeg-8.1.4.tar.xz` (<https://ffmpeg.org/releases/>) | LGPL 2.1 or later | `8155bdaf6640bfcec206d543a152832d1737a225eb64edf7d9e4f912f0f04bac` |
| `lame-4.1.tar.gz` (LAME, MP3 encoder, <https://lame.sourceforge.io>) | LGPL 2.0 or later (`licenses/LAME-LGPL-2.0.txt`) | `9e429838b6f7d222c1c8b13aba22adf51a3dbb5e85ef835a1a9dc3d17967bb11` |
| `opus-1.6.1.tar.gz` (Opus, <https://opus-codec.org>) | BSD 3-Clause (`licenses/Opus-LICENSE.txt`) | `6ffcb593207be92584df15b32466ed64bbec99109f007c82205f0194572411a1` |

The same three archives, unchanged, with the build recipe, are published with each release
as `dubilant-VERSION-macos-ffmpeg-source.tar`.

### Replacing the FFmpeg programs (macOS)

The programs are static, so changing the libraries means compiling them again. The
`dubilant-VERSION-macos-ffmpeg-source.tar` archive holds only the three source archives and the
build script: running `build` also needs the whole repository (`packaging/`, `src/`, the lock
file). On an Apple Silicon Mac with the Xcode command line tools and `pkg-config` (installed
apart, for example `brew install pkgconf`), check out the repository at the release tag, put the
three archives where `packaging/build.py fetch-ffmpeg` would (or run that command), change the
code, update the hashes in `packaging/ffmpeg.toml`, and run `packaging/build.py compile-ffmpeg`,
then `build`.

You may also replace `ffmpeg` and `ffprobe` inside `dubilant.app/Contents/Frameworks/ffmpeg/bin/`.
That changes the application's local signature, which then no longer matches, so macOS may
refuse to open it or show another warning. Signing it again on your own Mac
(`codesign --force --deep --sign - dubilant.app`) is the usual remedy, but this has not been
tried here: nothing in this project has been verified on a real Mac yet.

## Deno

- Project: <https://deno.com>
- Version: Deno 2.9.8
- License: MIT (`licenses/Deno-LICENSE.txt`).
- Source code of this version: <https://github.com/denoland/deno/tree/v2.9.8>
- Binary: copied unmodified from the `deno` 2.9.8 wheel on PyPI, published by the Deno
  authors (<https://pypi.org/project/deno/2.9.8/>). `uv.lock` pins its SHA256 for each
  platform.

Deno is one program that already contains other software, including:

| Component | License | Text |
|---|---|---|
| V8 JavaScript engine (<https://v8.dev>) | BSD 3-Clause | `licenses/V8-LICENSE.txt` |
| ICU and its Unicode data (<https://icu.unicode.org>) | Unicode License V3 | `licenses/ICU-LICENSE.txt` |
| TypeScript compiler (<https://www.typescriptlang.org>) | Apache 2.0 | `licenses/Apache-2.0.txt` |

It is also linked with many Rust libraries under their own licenses, mostly MIT and Apache
2.0. This list does not name each of them; their names and versions are in the `Cargo.lock`
file of the source code above.

## yt-dlp-ejs

- Project: <https://github.com/yt-dlp/ejs>
- Version: yt-dlp-ejs 0.9.0
- License: the Unlicense. Its JavaScript files contain astring (MIT) and meriyah (ISC).
- License texts and copyright notices of all three: `licenses/yt-dlp-ejs-LICENSE.txt`.
