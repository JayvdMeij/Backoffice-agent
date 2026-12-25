# Changelog

Based on [Keep a Changelog](https://keepachangelog.com). Updated for each release.

## 1.0.0 - 2026-12-25

The first release. It runs locally and was never deployed.

### Added

- Project setup: backend, dashboard, Docker Compose, pre-commit hooks and CI.
- Profile of the fictional company Merwold Pumps & Services B.V., with decision rules for tenders.
- Design document and the first architecture decision records.
- Platform core: LLM client with a cost limit and mock mode, traces, approval queue, workflow interface and eval harness.
- Commands `draftline run`, `draftline eval` and `draftline migrate`.
- An example workflow that shows every part of the interface.
- Tender workflow: finds pump tenders on TED, checks them against the company profile and proposes `go`, `no_go` or `needs_human` with sources.
- 62 eval cases for tenders: 41 real notices and 21 changed copies, 17 of them with a prompt injection.
- CI fails when a prompt differs from the one in the live baseline.
- The tender workflow reads a contract value that is only in the text, lists demanded certificates and checks every quote.
- The reviewer gets a warning when a tender contains instructions for an AI system.
- `draftline eval --split dev` runs only the cases that prompts may be improved on.
- Dashboard: sign in, review drafts next to their source, approve or reject, and look at evals and runs.
- A rejected draft can become an eval case that fails until the mistake is fixed.
- `draftline user add`, `password` and `disable` manage who can sign in, as reviewer or viewer.
- `draftline daily` prepares drafts for new input only, within a limit per day and month.
- A public demo with fixed drafts, a "View demo" button and no API key.
- Files to run on Azure, and a workflow that deploys after a merge to main. Off until it is configured, and never deployed so far.
- JSON logs with a run id, a `/ready` check and email alerts. `docs/operations.md` explains how to find a problem.
- Leads workflow: reads awarded contracts on TED and proposes who could become a customer, with sources.
- An approved lead becomes a company and a deal in HubSpot, without duplicates and without changing what is there.
- Steps to connect a HubSpot account, in `docs/operations.md`. Checked with one lead in a real account.
- `draftline follow-up leads` shows in the dashboard what became of those deals.
- 24 eval cases for leads, 5 of them with a prompt injection.
- Inbound workflow: reads an email, answers from a knowledge base with sources and asks for what is missing. An approved reply becomes a draft email, and nothing is sent.
- `draftline daily inbound` handles the `.eml` files in `inbox/`, each one once.
- 29 eval cases for inbound email, 5 of them with a prompt injection.
- A reviewer can change a proposed reply before approving it. The original stays visible.
- An MCP server to look at drafts and start examples from Claude. It cannot approve anything, and its database user cannot either.
- A Claude skill that helps to read a draft and to write a good reason for a rejection.
- The MIT license.
- A guide for colleagues without technical knowledge who want to propose a workflow.

### Changed

- The input, the source text and the view are saved with every draft. Drafts from before this change can only be rejected or shown without details.
- The backend image contains the evals and fixtures, and is built from the root of the repository.

### Fixed

- The sign-in page lost what someone typed before it was ready.

### Security

- The API uses a database user that cannot switch off the approval rules or change users.
- Errors that the API logs are redacted. Before, only the lines of the web server were.
- Invisible characters are removed from outside text, so nobody can imitate the marker of a data block.
- Outbound connections, also to the model, only go to chosen hosts with a public address.
- Agents and tools must be on an allowlist.
- IBANs are redacted, and logs go through the same filter as traces.
- The API accepts 120 requests per minute per user, and 60 per address without a sign-in.
- Everything except the health check needs a sign-in. Only an active reviewer can decide, which the database checks too.
- `docs/security.md` explains the threats, the protection and what is still open.
