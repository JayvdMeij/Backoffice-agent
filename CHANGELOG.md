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
- 37 eval cases for tenders, 28 of them real notices, and a first live baseline.
- CI fails when a prompt differs from the one in the live baseline.
