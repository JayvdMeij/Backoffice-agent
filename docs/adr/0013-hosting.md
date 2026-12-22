# 0013. Azure Container Apps, with a separate public demo

- Status: Accepted, but not carried out
- Date: 2026-12-22

> **Later on 2026-12-22:** Jay decided not to pay for hosting. The files are in the repository and CI compiles them, but nothing was ever deployed. What the text below says about Azure is the plan. The demo and the separate database user do work, also with `docker compose`.

## Context

The project has to run somewhere cheap. It needs containers, Postgres, a job at a fixed time, a place for secrets and a message when something fails. Visitors must be able to look around without costing money and without seeing real work.

## Decision

- **Azure Container Apps**, with one small Postgres server. Jay chose this from the options below.
- **Two versions of the same images.** The demo has fixed drafts, no API key and no active reviewer. The private version has the daily job. They share the server, but each has its own database and database user.
- **GitHub never gets a password.** It signs in to Azure with a short-lived token and only replaces images. A person applies `infra/` and types the secrets, which then only exist in Azure.
- **The demo goes live first.** If its check fails, the private version stays as it was.
- **The application does not own its tables.** Only the migrate job signs in as the owner. This closes a gap from [ADR 0007](0007-enforcing-approval.md): the application can no longer switch the approval rules off, or make itself a reviewer.

## Alternatives

Prices checked on 2026-12-22, per month and without VAT.

| Option | Cost | Why not |
|---|---|---|
| Azure Container Apps | about €17: €13.21 for Postgres B1ms and €4 for 32 GB. The first 180,000 vCPU-seconds of containers are free | chosen |
| Fly.io | at most about $23 for 4 containers and 2 small databases, less when they sleep | a scheduled container runs about once a day, not at a set time |
| Own server at Hetzner | €5.99 | cheapest, but we would maintain the server and build alerts ourselves. This type was not available on the day we looked |

Logs, alerts and file storage on Azure cost extra. We did not work out how much.

## Consequences

Containers sleep when nobody uses them, so the first visit after a while is slow. There is at most one copy of the backend, because the limits on requests and passwords are counted in its memory.

The database accepts connections from anywhere inside Azure, protected by a password and TLS. A private network would be better.
