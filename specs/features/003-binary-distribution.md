# Feature 003 — Standalone Binary Distribution

- **ID:** F003
- **Status:** Approved
- **Version:** 1.0.0
- **Priority:** High
- **Target release:** 1.0.0 (first published release)
- **Related:** ADR 004; F002 (optional `secretstorage` extra)

## 1. Overview

Distribute `dubilant` as a standalone executable for Linux x86_64 and Windows x86_64, built and published by GitHub Actions, together with a continuous-integration workflow and a manual release workflow that bumps the version, tags it and publishes a GitHub Release.

The executable is produced with PyInstaller in `--onefile` mode (ADR 004). Nothing under `src/` changes: the CLI, its commands, options and behavior are the same as in the Python installation. Distribution is a packaging concern outside the four application layers.

## 2. Goals

- Let users run `dubilant` without installing Python or uv.
- Build each binary natively on its target operating system.
- Prove each binary works (offline smoke test) before anything is published.
- Make a release a single manual action with a controlled version bump.
- Keep `pyproject.toml` the only source of the version.
- Publish verifiable artifacts (`SHA256SUMS`).

## 3. Non-goals

- macOS and Linux/Windows arm64 builds.
- Windows code signing and macOS notarization (documented as a risk; possible follow-up feature).
- Linux compatibility below glibc 2.35 (for example RHEL 8/9 through a manylinux container).
- Bundling FFmpeg.
- Installers, auto-update, package-manager packages, PyPI publication.
- Any change to `src/`, to CLI interfaces, or to runtime dependencies.
- Live downloads in any workflow.

## 4. Functional Requirements

### FR-001: PyInstaller as a build-only dependency

- PyInstaller is declared only in the `build` dependency group of `pyproject.toml` as `pyinstaller>=6.22,<7` and locked in `uv.lock`.
- It is not in `[project].dependencies`, in any optional extra, or in the `dev` group, and the default `uv sync --locked` does not install it.
- Builds install it explicitly with `--group build`.

### FR-002: Entry point and build options

- `packaging/pyinstaller_entry.py` imports the Typer `app` from `dubilant.presentation.cli` and calls `app(prog_name="dubilant")`, so help text shows `Usage: dubilant` regardless of the file name.
- `packaging/build.py` runs PyInstaller with `--onefile --name dubilant --copy-metadata dubilant` and no `.spec` file, and also provides the `smoke` and `package` subcommands used by the workflows. It never invokes a shell.
- Package metadata is copied so `dubilant --version` reports the project version through `importlib.metadata`. No hidden imports are added unless the smoke test requires them.

### FR-003: Targets

| Target | Runner | Archive |
|---|---|---|
| Linux x86_64 | `ubuntu-22.04` (glibc 2.35) | `dubilant-X.Y.Z-linux-x86_64.tar.gz` |
| Windows x86_64 | `windows-latest` | `dubilant-X.Y.Z-windows-x86_64.zip` |

- Each binary is built on its native runner with Python 3.13.
- The Linux binary requires glibc 2.35 or newer; the workflow fails if the executable or any shared library bundled into it (read from PyInstaller's `Analysis-00.toc`) references a newer glibc symbol version (`packaging/build.py glibc`).
- If `ubuntu-22.04` is retired by GitHub, the runner choice must be revisited through a new decision before changing it.

### FR-004: `secretstorage` in the Linux binary

- The Linux binary is built with the `browser-cookies` extra (`uv sync --locked --group build --extra browser-cookies`) so that `--cookies-from-browser` can use the desktop keyring. A frozen executable cannot install the extra afterwards.
- The Windows binary is built without the extra, and `secretstorage` must not be bundled in it.
- This is a packaging exception for the executable only. F002 behavior is unchanged: cookies are used only when `--cookies-from-browser` is passed, and the extra remains optional and Linux-only for Python installations.
- The build verifies the policy: `secretstorage` appears in the frozen-module table on Linux and PyInstaller does not report it as a missing module; it is absent on Windows.

### FR-005: FFmpeg

FFmpeg is not bundled. The existing `shutil.which`-based detection works unchanged in the executable. The README documents installing FFmpeg and placing it on `PATH`.

### FR-006: Continuous integration

`ci.yml` runs on pull requests and on pushes to `main`:

- `uv sync --locked` and `uv run pytest` on Ubuntu and Windows.
- `uv run ruff check .`, `uv run ruff format --check .` and `uv run pyrefly check` on Ubuntu.
- After the checks pass, the reusable binary build (FR-007).

### FR-007: Reusable binary build and offline smoke test

`build-binaries.yml` (`workflow_call`) builds both binaries, runs the smoke test on each, packages them and produces `SHA256SUMS`. The smoke test uses no network and downloads no media:

- `dubilant --version` prints exactly `dubilant <version in pyproject.toml>`.
- `dubilant --help` exits 0, shows `Usage: dubilant` and lists `inspect`, `formats`, `download` and `browsers`.
- `dubilant browsers` exits 0.
- `dubilant inspect https://example.com/x` exits 1 (unsupported platform) without a traceback.

The smoke test runs the executable with a plain-output environment: variables that make Typer and Rich force terminal output (`GITHUB_ACTIONS`, `FORCE_COLOR`, `PY_COLORS`, `CLICOLOR_FORCE` and similar) are removed, `NO_COLOR=1`, `COLUMNS=200` and `TERM=dumb` are set, and ANSI sequences are stripped from the `--help` text before it is checked. Without this, `--help` is colored on GitHub Actions runners and the `Usage: dubilant` check fails.

### FR-008: Package contents

- Each archive contains one top-level directory named like the archive without its extension, holding only the executable (`dubilant` or `dubilant.exe`), `LICENSE` and `README.md`. No FFmpeg.
- `SHA256SUMS` lists both archives and is verifiable with `sha256sum -c SHA256SUMS`.

### FR-009: Manual release workflow and versioning

`release.yml` is started manually (`workflow_dispatch`) from `main` with these inputs:

- `bump`: `patch`, `minor`, `major` or `current`.
- `version`: optional explicit version. When set it takes precedence over `bump` and must match strict `X.Y.Z` semantic versioning (no `v` prefix, pre-release or build suffix, or leading zeros). The workflow does not check that it is greater than the current version; only an existing tag is refused.

Flow:

1. **Prepare:** compute the target version (`uv version --bump <bump> --dry-run`, or the explicit version, or the current one), validate it, and fail if the tag `vX.Y.Z` already exists.
2. **Gates:** run the same checks as CI against the base commit.
3. **Build:** apply the version with `uv version`, build, smoke-test and package both binaries, and create `SHA256SUMS`.
4. **Publish**, only if every earlier job succeeded: apply the same version, create the commit `Release vX.Y.Z` that changes only the version lines of `pyproject.toml` and `uv.lock`, create the annotated tag `vX.Y.Z`, push both with `git push --atomic`, then create the GitHub Release with the two archives and `SHA256SUMS`.

If any step before publishing fails, nothing is committed, tagged or released. If the base `main` moved while the workflow was running, the atomic push is rejected and nothing is published. The first release is `1.0.0`, created with `version: 1.0.0`.

### FR-010: Publishing credentials

`main` is protected, with an exception for the release bot:

- The push of the release commit and tag uses a repository **deploy key** with write access (secret `RELEASE_DEPLOY_KEY`), used only by the checkout in the publish job, never the default `GITHUB_TOKEN`. The deploy key must be allowed to bypass the branch ruleset (and the tag ruleset for `v*`, when one exists).
- `gh release create` uses the default `GITHUB_TOKEN` with `contents: write`, only in the publish job.
- The release workflow fails early, before any build, if the secret is not configured.
- No credential is stored in the repository. The README documents the setup (see section 6).

### FR-011: Workflow security

- `permissions: {}` at the top of every workflow, with the minimum `contents: read` per job, except `contents: write` in the publish job only.
- Every third-party action is pinned by full commit SHA, with the version in a comment. Dependabot updates the actions.
- `persist-credentials: false` on every checkout except the publish job, which needs the deploy key to push.
- No `pull_request_target`. Workflow inputs and context values reach scripts through `env:`, never through direct expression interpolation in `run:`.
- `concurrency` group `release` prevents two releases running at once.
- Dependency caches are disabled.

### FR-012: Documentation

The README documents downloading and verifying the binary, installing FFmpeg, the minimum glibc, the unsigned-binary SmartScreen warning, the `TMPDIR` workaround for a `noexec` `/tmp`, and the release process including the deploy key setup.

## 5. Security and Legal Constraints

- No DRM circumvention or access-control bypass is introduced.
- Workflows never run live downloads, never use cookies or accounts, and never log credentials.
- Binaries are unsigned in this feature; users verify integrity with `SHA256SUMS`.
- The binary embeds third-party packages under their own licenses (for example MIT, BSD, Apache-2.0). Shipping a consolidated third-party notice file is a known follow-up.

## 6. Release Prerequisites (one-time, by the repository owner)

1. Generate a key without passphrase: `ssh-keygen -t ed25519 -N "" -C "dubilant-release" -f dubilant_release_key`.
2. Repository **Settings → Deploy keys → Add deploy key**: paste `dubilant_release_key.pub` and enable **Allow write access**.
3. Repository **Settings → Secrets and variables → Actions → New repository secret**: name `RELEASE_DEPLOY_KEY`, value the full content of the private file `dubilant_release_key`.
4. Delete the local key files after storing them.
5. In the ruleset of `main`, allow the deploy key to bypass it; do the same for the tag ruleset for `v*`, if any.

The GitHub documentation checked while writing this spec lists deploy keys as a ruleset bypass actor only for GitHub Enterprise Server. Whether the option is available on github.com for this repository is **not verified**; if it is not offered, the fallback is a GitHub App with bypass permission, which requires a spec revision.

## 7. Testing Strategy

- A pytest test verifies that PyInstaller is only in the `build` group and not in the default dependencies, extras or locked default groups (`tests/test_optional_dependencies.py`).
- The offline smoke test (FR-007) is run by CI on both operating systems for every pull request.
- Workflow YAML is validated syntactically; the commit, tag and atomic-push logic is exercised locally against a throwaway bare repository.
- No test or workflow depends on live third-party services, real accounts or private content.

## 8. Acceptance Criteria

- [x] PyInstaller is not in `[project].dependencies` and is not installed by the default `uv sync --locked`; a test verifies it.
- [x] The Linux executable builds locally, `--version`, `--help`, `browsers` and `inspect` behave as in FR-007, and `secretstorage` is bundled and not reported missing.
- [x] The release archive contains only the executable, `LICENSE` and `README.md`, and `sha256sum -c SHA256SUMS` passes locally for the Linux archive.
- [x] The diff does not touch `src/`.
- [ ] A pull request fails if any gate fails; pytest runs on Ubuntu and Windows (verified on the first CI run).
- [ ] The smoke test passes on Windows and on the `ubuntu-22.04` runner, and the Windows build has no `secretstorage` (verified on the first CI run).
- [ ] The Linux binary references no glibc symbol version newer than 2.35 (checked by the workflow on the runner).
- [ ] A release with `version: 1.0.0` produces commit `Release v1.0.0` touching only `pyproject.toml` and `uv.lock`, tag `v1.0.0`, `dubilant --version` equal to `dubilant 1.0.0`, and a GitHub Release with the two archives and `SHA256SUMS` (first real release).
- [ ] A failing build leaves no commit, tag or release; an existing tag is refused; an invalid `version` is refused (workflow behavior on GitHub).
- [ ] Only the publish job has `contents: write`; every action is pinned by SHA; no repository secret other than `RELEASE_DEPLOY_KEY` is used.

## 9. Implementation Status

Implemented and verified locally on Linux (build, smoke test, packaging, version and push logic against a local bare repository). The workflows have not run on GitHub yet; items above marked unchecked are verified by the first CI run and the first release.
