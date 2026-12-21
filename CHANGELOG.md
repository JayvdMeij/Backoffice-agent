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
- 52 eval cases for tenders, 41 of them real notices, with a live baseline for two versions.
- CI fails when a prompt differs from the one in the live baseline.
- The tender workflow reads a contract value that is only in the text, lists demanded certificates and checks every quote.
- `draftline eval --split dev` runs only the cases that prompts may be improved on.
