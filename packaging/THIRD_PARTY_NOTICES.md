# Third-party notices

The standalone `dubilant` executables include FFmpeg (`ffmpeg` and `ffprobe` with their
shared libraries), the Deno JavaScript runtime and the yt-dlp-ejs solver scripts. dubilant
runs FFmpeg and Deno as separate programs; it does not link to them.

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

## Replacing the FFmpeg libraries

FFmpeg is linked as shared libraries. To use a modified version, rebuild the executable
from the dubilant sources with a different archive pinned in `packaging/ffmpeg.toml`, or run
dubilant from source, where it uses the FFmpeg available on `PATH`.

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
