# 0002. PostgreSQL with SQLAlchemy and Alembic

- Status: Accepted
- Date: 2026-12-21

## Context

Drafts, approvals and traces must survive restarts. The approval rule depends on a reliable status check. The live version will run in containers.

## Decision

PostgreSQL, with SQLAlchemy for access and Alembic for migrations. Phase 0 only adds the database to Docker Compose. The first tables come with the platform core.

## Alternatives

- **SQLite.** No server needed, but container disks are often temporary, and an API and a scheduled job would write to the same file.
- **A hosted backend service.** Includes login, but it hides the approval logic this project wants to show.

## Consequences

Local development and production use the same database. Integration tests need a running Postgres. Evals must not need one: they write to files, so they stay easy to run.
