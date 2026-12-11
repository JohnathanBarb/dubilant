# Feature 002 — Optional Browser Cookie Authentication

**ID:** F002  
**Status:** Implemented; independent review pending  
**Version:** 1.0.0  
**Priority:** High

## 1. Overview

Allow users to explicitly ask yt-dlp to extract cookies from a supported browser for a single inspect, formats, or download operation. Authentication remains disabled unless the user supplies `--cookies-from-browser`. The application delegates extraction and decryption to yt-dlp.

The `browsers` command reports yt-dlp-supported browser identifiers and best-effort local application/default-profile presence. It does not read browser cookie databases, inspect cookie contents, access the operating system keyring, or test decryption.

## 2. Goals

- Support the yt-dlp `cookiesfrombrowser` parameter using an application-owned configuration type.
- Share the optional configuration across `inspect`, `formats`, and `download` through the composition root.
- List supported browser identifiers and non-invasive detection hints.
- Keep the `secretstorage` dependency optional and Linux-only.
- Translate invalid configuration and cookie extraction failures into clear, sanitized errors.

## 3. Non-goals

- Cookie files, including Netscape-format files, export or persistence.
- Automatic authentication, browser login, credential storage, or profile management.
- Implementing cookie extraction, decryption, or keyring access in dubilant.
- DRM circumvention or bypassing a site's access restrictions.
- Verifying whether a browser's cookies can be decrypted or whether they authorize access.

## 4. Functional Requirements

### FR-001: Opt-in browser cookies

The following commands accept an optional browser identifier:

```text
dubilant inspect <URL> --cookies-from-browser BROWSER
dubilant formats <URL> --cookies-from-browser BROWSER
dubilant download <URL> --cookies-from-browser BROWSER
```

- With the option omitted, no browser cookies are used.
- Accept only a supported browser identifier, not keyring, profile, container, or arbitrary yt-dlp browser-specification syntax.
- Pass the application-owned configuration from presentation through the composition root to the yt-dlp adapter.
- Only the adapter maps the configuration to yt-dlp's native `cookiesfrombrowser` parameter.
- yt-dlp remains responsible for accessing and decrypting cookies.

### FR-002: Browser listing and detection

`dubilant browsers` lists identifiers supported by the installed yt-dlp version and, where the current operating system allows, reports separately:

- whether yt-dlp supports the identifier;
- whether an application executable or known application data directory was detected;
- whether the default profile directory appears to exist.

Detection is heuristic and uses executable lookup and filesystem metadata only. It must not read cookie database files or contents, query Keyring, or claim that authentication/decryption will work. Unknown or unsupported detection paths are reported as unavailable.

### FR-003: Optional Linux dependency

The `browser-cookies` optional extra declares `secretstorage` only for Linux with a platform marker. A normal installation and installations on Windows/macOS must not install this dependency through the extra.

### FR-004: Safe error handling

- Invalid or unsupported browser identifiers produce a clear application error without including raw yt-dlp exception text.
- A missing `secretstorage` installation produces a clear message naming the optional extra.
- Authentication and cookie extraction failures are translated to sanitized application errors. Raw engine logs, cookie contents, tokens, and credentials must not be shown or logged.
- Errors must not recommend bypassing access controls or retrying with additional credentials.

## 5. Security and Legal Constraints

- Cookie use is an explicit per-command choice; there is no default or persisted authentication configuration.
- Users are responsible for only using cookies for content they are authorized to access.
- Do not implement custom cookie database readers, decryption, keyring access, or credential storage.
- Do not read or log cookie values, tokens, or sensitive headers.
- Do not bypass DRM or technical access restrictions.

## 6. Testing Strategy

Deterministic tests must cover:

- no browser option produces no yt-dlp cookie parameter;
- a selected browser maps to the native yt-dlp parameter for inspection and download;
- `browsers` reports supported identifiers and mocked executable/profile detection without opening cookie databases or querying a keyring;
- invalid browser configuration and missing `secretstorage` errors are sanitized;
- the optional dependency marker is Linux-only;
- no test depends on a real browser, account, keyring, cookie database, or live media request.

## 7. Acceptance Criteria

- [x] Browser cookie option is available on inspect, formats, and download.
- [x] Authentication remains off by default.
- [x] `dubilant browsers` distinguishes engine support from heuristic app/profile detection.
- [x] Browser detection does not read cookie databases or query Keyring.
- [x] `secretstorage` is an optional Linux-only extra.
- [x] Errors are clear and sanitized.
- [x] Deterministic tests cover the listed paths without real accounts or browsers.
- [x] pytest, Ruff, Pyrefly, lock synchronization, and diff checks pass.

## 8. Implementation Status

Implementation and local quality gates are complete. The project still requires independent QA and code review before commit.
