# ADR 003 — Use Typer for CLI

**Status:** Accepted  
**Date:** 2026-12-10

## Context

The application needs a structured CLI with subcommands, typed arguments, options, and help documentation.

## Decision

Use Typer as the CLI framework.

## Consequences

Positive:
- Type-annotated command definitions.
- Convenient subcommand organization.
- Integrated help generation.
- Good integration with Pydantic ecosystem.

Negative:
- Additional runtime dependency.
- CLI framework becomes an infrastructure concern of the presentation layer.

## Constraints

- Typer imports must remain inside presentation.
- CLI commands must delegate to application use cases.
- Business rules must not be implemented inside commands.