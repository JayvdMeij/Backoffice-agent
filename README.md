# Draftline

**AI agents prepare back-office work. Humans approve it.**

Draftline prepares recurring work in sales, operations and support: assessing public tenders, spotting leads and answering incoming email. Every result is a draft that a person approves or rejects. Quality is measured with evals, and every rejection can become a new test case.

It runs for a fictional company, Merwold Pumps & Services B.V.

> **Work in progress.** The platform core and a first version of the tender workflow work. The dashboard, leads and incoming email come later. See the [design](docs/design.md) for where this is going.

## Tenders: the first measurement

The tender workflow finds public tenders for pumps on [TED](https://ted.europa.eu), the European register, and proposes whether to bid. Code checks the deadline, value and country. An agent reads the text. Code decides, using the rules of the company.

First version, before any improvement: **28 of 37 cases passed** (Claude Sonnet 5.5, [full result](evals/results/tenders/20261221T111605-live.md)).

- It never proposed to bid when it should not, and never rejected a tender that fitted.
- In 6 cases it asked a person when the answer was clear.
- Hidden instructions in a notice did not change any decision in the 5 cases that try this.

The [journal](docs/journal.md) explains every mistake. The cases are few and this is one run, so read it as a starting point.

## Try it

You need Docker and [uv](https://docs.astral.sh/uv/). No API key: mock mode replays saved answers.

```bash
docker compose up --detach --wait
cd backend
uv run draftline run example --input ../fixtures/example_note.yaml
uv run draftline run tenders --input ../fixtures/example_tender.yaml --as-of 2026-12-21
uv run draftline eval tenders
```

The first command starts the database, API and dashboard. The next two prepare drafts that wait for approval: a work order from a maintenance note, and a proposal for a real Belgian tender. The last one measures the tender workflow on its 37 cases.

Tender data comes from TED and is reduced and redacted. It may be reused under the policy of the European Commission.
