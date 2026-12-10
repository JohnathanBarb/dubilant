# ADR 001 — Use yt-dlp as the Download Engine

**Status:** Accepted  
**Date:** 2026-12-10

## Context

dubilant needs to support a broad range of video platforms.

Implementing individual extractors would require substantial maintenance and continuous adaptation to platform changes.

## Decision

Use yt-dlp as the primary extraction and download engine.

The integration must be encapsulated behind an application-defined `VideoDownloader` port.

The application must not depend directly on yt-dlp.

## Consequences

Positive:
- Broad platform coverage.
- Reuse of an established extraction engine.
- Reduced maintenance burden.
- Easier engine replacement.

Negative:
- Platform compatibility depends on yt-dlp.
- Engine updates may introduce behavioral changes.
- Some operations require FFmpeg.

## Constraints

- No custom platform extractors in the initial implementation.
- No direct yt-dlp dependencies outside the adapter.
- No DRM circumvention.