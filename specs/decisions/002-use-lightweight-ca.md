# ADR 002 — Use Lightweight Clean Architecture

**Status:** Accepted  
**Date:** 2026-12-10

## Context

The project needs to isolate CLI behavior, application workflows, and external download infrastructure.

The download engine may be replaced in the future.

## Decision

Adopt a lightweight Clean Architecture approach with four layers:

- Domain.
- Application.
- Infrastructure.
- Presentation.

Use application-defined ports to isolate external integrations.

## Consequences

Positive:
- Testable application logic.
- Replaceable infrastructure.
- Clear responsibility boundaries.

Negative:
- Additional interfaces and models.
- Some structural overhead compared to a single-module CLI.

## Constraints

- Do not introduce abstractions without concrete requirements.
- Keep the project appropriate for a small CLI application.