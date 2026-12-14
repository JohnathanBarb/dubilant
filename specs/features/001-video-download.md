# Feature 001 — Video Download

**ID:** F001  
**Status:** Approved
**Version:** 1.3.0 (1.1.0 loads only the Reddit and YouTube extractors, FR-009; 1.2.0 adds
cancellation to the port, F004; 1.3.0 removes the files of a failed download, FR-008)\
**Priority:** Critical  
**Target release:** 0.1.0

## 1. Overview

Implement the core video downloading functionality of dubilant.

Users must be able to inspect media URLs, discover available formats, configure download options, and download media through a consistent CLI interface.

The implementation must use yt-dlp through the project's downloader abstraction.

## 2. Goals

- Support a broad range of platforms supported by the underlying engine.
- Provide a consistent download interface.
- Allow users to inspect media metadata.
- Allow users to select download quality.
- Support video and audio-only downloads.
- Provide download progress information.
- Handle errors consistently.

The initial supported platforms for this implementation are Reddit and YouTube.

## 3. Non-goals

The initial feature does not include:

- Playlist downloading.
- Batch downloads.
- Download queues.
- Download history.
- Persistent user profiles.
- TUI.
- Cloud synchronization.
- DRM circumvention.
- Automatic authentication or access restriction bypass.

## 4. Functional Requirements

### FR-001: Download media

The user must be able to download media from a supported URL.

Command:

```bash
dubilant download <URL>
```

Requirements:

- URL is required.
- Output directory is configurable.
- Default output directory is the current working directory.
- Format selection must have a sensible automatic default.
- Download progress must be displayed.
- Successful downloads must display the resulting file location.

### FR-002: Inspect media

The user must be able to inspect a URL without downloading its content.

Command:

```bash
dubilant inspect <URL>
```

The inspection result must include, when available:

- Title.
- Extractor or platform.
- Duration.
- Uploader.
- Available formats.
- Media availability information.

The application must not download the media during inspection.

### FR-003: List available formats

The user must be able to inspect available formats.

Command:

```bash
dubilant formats <URL>
```

Format information should include:

- Format identifier.
- Extension.
- Resolution.
- Video codec.
- Audio codec.
- Approximate file size when available.

The output must not expose raw engine objects.

### FR-004: Select quality

The user must be able to specify a preferred quality.

Examples:

```bash
dubilant download <URL> --quality 720p
dubilant download <URL> --quality 1080p
dubilant download <URL> --quality best
```

The application must select the best compatible format matching the requested quality.

If the requested quality is unavailable, the application must report the situation clearly rather than silently selecting an unexpected format.

The default quality is `best`.

### FR-005: Audio-only download

The user must be able to download audio without video.

Command:

```bash
dubilant download <URL> --audio-only
```

Requirements:

- The user can specify an audio output format.
- The default audio format is `mp3`.
- FFmpeg must be detected when required.
- Missing processing dependencies must produce actionable errors.

### FR-006: Configure output directory

The user must be able to select an output directory.

Command:

```bash
dubilant download <URL> --output ./downloads
```

Requirements:

- Create the output directory when necessary.
- Validate write permissions.
- Display the final output location.
- Avoid unintended overwrites.

### FR-007: Progress reporting

The application must display download progress.

Information should include, when available:

- Percentage completed.
- Download speed.
- Downloaded size.
- Estimated remaining time.

Progress reporting must be independent of yt-dlp-specific callback structures.

### FR-008: Error handling

The application must provide understandable messages for:

- Invalid URLs.
- Unsupported platforms.
- Unavailable media.
- Authentication requirements.
- Network errors.
- Unavailable formats.
- Filesystem permission errors.
- Missing FFmpeg.
- Download failures.
- Downloads cancelled by the user.

Unexpected programming errors must not be silently swallowed.

A download that fails, for any reason, removes the files it created, so that the next attempt
does not report that the file already exists. This holds for the CLI and the window.

- Removed: only files with a name yt-dlp writes for this media (media, stream, temporary and
  partial files) that did not exist when the download started. Files that were there before, and
  files another program created (for example `.pt.srt`, `.txt` or `.info.json`), stay.
- The original error is still the one reported. If a file cannot be removed, that is added to the
  message and does not replace the reason.
- A download with a missing part is a failure, never a success: a request is retried 3 times
  and unavailable fragments are not skipped.
- Known gap (found by QA, accepted by the owner): when FFmpeg performs the download (live streams and some HLS),
  or when the server does not send the file size, a truncated file can still be reported as
  success.
- Interrupting the CLI with Ctrl+C is not covered and may leave partial files.

### FR-009: Only Reddit and YouTube

The engine must not leave Reddit and YouTube, neither for the URL the user typed nor for any URL found afterwards.

- The adapter loads only the Reddit and YouTube extractors of yt-dlp (`allowed_extractors`); the generic extractor is never loaded.
- **A Reddit post that links to any other site is rejected** with the unsupported platform error and a fixed message, without a traceback. This includes links to images and galleries. A Reddit post that links to YouTube keeps working.
- yt-dlp has no extractor for `v.redd.it`, `redd.it`, Reddit `/s/` share links and `reddit.com/video/<id>`: they worked through the generic extractor. A small resolver in the adapter follows their redirect and continues only when it ends on a Reddit post. It extracts no media. Redirects are followed by the HTTP client of yt-dlp, so only the final address is checked, not the ones in between.
- Other addresses without a matching extractor are rejected the same way, for example YouTube search results, the YouTube home page, subreddit listings and `consent.youtube.com` (an open redirect). The same applies to the embedded Reddit player (`reddit.com/link/<id>/video/<id>/player`) and to posts written as `reddit.com/u/<name>/comments/<id>`; use the normal address of the post.
- A short or share link that does not end on a post fails with a message asking for the full address of the post.
- The host of an accepted URL is normalized (lower case, no trailing dot, no default port) before it reaches the engine.
- `allowed_extractors` does not stop a playlist entry from naming another extractor, so the adapter also refuses to register any extractor outside the list.

## 5. CLI Interface

Initial command structure:

```bash
dubilant --help

dubilant download <URL>
dubilant download <URL> --quality 720p
dubilant download <URL> --audio-only
dubilant download <URL> --output ./downloads

dubilant inspect <URL>
dubilant formats <URL>

dubilant --version
```

Options must have descriptive help messages.

## 6. Application Contracts

The application must interact with the downloader through a dedicated port.

The port must support:

- Media inspection.
- Format discovery.
- Download execution.
- Progress reporting.
- Cancellation: the caller may pass an optional signal. When it is set, the download stops,
  the partial files of that download are removed and a cancellation error is raised (F004
  FR-009). Without a signal nothing is cancelled. Failed downloads are cleaned up with or
  without a signal (FR-008).

All inputs and outputs must use application-owned types.

No yt-dlp-specific object may cross the adapter boundary.

## 7. Data and Persistence

The initial version does not require an application database or YAML storage.

Download output is written directly to the filesystem.

Configuration persistence and download history are deferred to future specifications.

## 8. Security and Legal Constraints

- Only support downloads the user is authorized to perform.
- Do not bypass DRM or technical access restrictions.
- Do not execute URLs or metadata as shell commands.
- Do not expose credentials in logs.
- Treat extracted filenames as untrusted input.
- Validate output paths.
- Do not silently overwrite existing files.

## 9. Acceptance Criteria

### Download
- [x] User can download media from a supported URL.
- [x] User can specify output directory.
- [x] User can specify quality.
- [x] User can download audio only.
- [x] Download progress is displayed.
- [x] Final output path is displayed.

### Inspection
- [x] User can inspect media without downloading.
- [x] Metadata is normalized.
- [x] Available formats can be listed.

### Reliability
- [x] Invalid URLs produce understandable errors.
- [x] Unsupported platforms produce understandable errors.
- [x] Missing FFmpeg is handled correctly.
- [x] Filesystem errors are handled correctly.
- [x] Existing files are not unintentionally overwritten.

### Engineering
- [x] Application does not depend on yt-dlp.
- [x] Infrastructure adapter implements the application port.
- [x] Unit tests cover application behavior.
- [x] Deterministic adapter tests cover the downloader boundary.
- [x] Ruff passes.
- [x] Pyrefly passes.
- [x] pytest passes.

## 10. Dependencies

- yt-dlp.
- FFmpeg for operations requiring media processing.

## 11. Implementation Status

**Status:** Implemented.

The automated suite uses a fake engine and does not make live requests to Reddit or YouTube.
Implementation follows the approved architecture and development plan.
