# Changelog

Based on [Keep a Changelog](https://keepachangelog.com). Updated for each release.

## Unreleased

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

### Changed

- The input, the source text and the view are saved with every draft. Drafts from before this change can only be rejected or shown without details.

### Security

- Invisible characters are removed from outside text, so nobody can imitate the marker of a data block.
- Outbound connections, also to the model, only go to chosen hosts with a public address.
- Agents and tools must be on an allowlist.
- IBANs are redacted, and logs go through the same filter as traces.
- The API accepts 120 requests per minute per user, and 60 per address without a sign-in.
- Everything except the health check needs a sign-in. Only an active reviewer can decide, which the database checks too.
- `docs/security.md` explains the threats, the protection and what is still open.
