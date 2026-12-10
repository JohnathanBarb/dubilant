# AGENTS.md

# dubilant — Agent Guidelines

## 1. Mandatory Reading

Before performing any task, agents MUST read:

1. `specs/ARCHITECTURE.md`
2. `PLAN.md`
3. Relevant specifications under `specs/features/`
4. Relevant ADRs under `specs/decisions/`

`specs/ARCHITECTURE.md` is the canonical architecture document. Relevant specifications and accepted ADRs are also sources of truth.

## 2. General Rules

- Follow approved specifications.
- Respect the architectural boundaries in `specs/ARCHITECTURE.md`.
- Prefer simple solutions.
- Avoid unnecessary abstractions.
- Do not implement undocumented features.
- Do not modify unrelated modules.
- Do not introduce dependencies without justification.
- Before adding local type stubs, check for maintained public stub packages and prefer one compatible with the locked runtime dependency; use local stubs only when no suitable package exists.
- Do not silently change existing behavior.

## 3. Technology Rules

- Use uv for dependency management.
- Use Pydantic for runtime validation where appropriate.
- Use Typer exclusively in the presentation layer.
- Use yt-dlp exclusively through its infrastructure adapter.
- Use FFmpeg through controlled system integration.
- Use Ruff for linting and formatting.
- Use Pyrefly for static type checking.
- Use pytest for automated tests.

## 4. Architecture Rules

- Domain must not depend on infrastructure.
- Application must depend on abstractions.
- Infrastructure implements application ports.
- Presentation must delegate to application use cases.
- No raw yt-dlp objects outside the adapter.
- No business logic in CLI commands.

## 5. Development Workflow

Before implementation:

1. Read the relevant specification.
2. Inspect existing code.
3. Identify affected layers.
4. Identify dependencies and risks.
5. Define implementation steps.
6. Identify required tests.

After implementation:

1. Run relevant tests.
2. Run Ruff.
3. Run Pyrefly.
4. Review architectural boundaries.
5. Update PLAN.md when progress changes.
6. Report completed work and unresolved issues.

- Commit changes after QA and code review validate them; report the commit hash and keep unrelated or unvalidated changes out of the commit.

## 6. Testing

- Write tests for new functionality.
- Keep tests deterministic.
- Mock external engine behavior in unit tests.
- Isolate integration tests.
- Never depend on unauthorized content.
- Never weaken tests simply to make them pass.

## 7. Security and Legal Requirements

- Do not implement DRM circumvention.
- Do not bypass technical access restrictions.
- Do not execute user-provided shell commands.
- Do not expose credentials in logs.
- Validate filesystem paths.
- Treat external metadata as untrusted input.

## 8. Scope Control

Agents MUST NOT:

- Implement features outside approved specifications.
- Modify accepted ADRs without proposing a replacement or revision.
- Change public CLI interfaces without approval.
- Add new architecture layers without justification.
- Claim tests or quality checks passed without executing them.

If a requirement is ambiguous or conflicts with an existing decision, stop and request clarification.

## 9. Completion Report

Every completed task must report:

- Summary of implementation.
- Files modified.
- Tests created or modified.
- Quality checks executed.
- Results.
- Known limitations.
- Deviations from the specification, if any.
