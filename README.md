# Draftline

**AI agents prepare back-office work. Humans approve it.**

Draftline prepares recurring work in sales, operations and support: assessing public tenders, spotting leads and answering incoming email. Every result is a draft that a person approves or rejects. Quality is measured with evals, and every rejection can become a new test case.

It runs for a fictional company, Merwold Pumps & Services B.V.

> **Work in progress.** The platform core and a first version of the tender workflow work. The dashboard, leads and incoming email come later. See the [design](docs/design.md) for where this is going.

## Tenders: measured twice

The tender workflow finds public tenders for pumps on [TED](https://ted.europa.eu), the European register, and proposes whether to bid. Code checks the deadline, value and country. An agent reads the text. Code decides, using the rules of the company.

Both versions on the same 52 cases, Claude Sonnet 5.5:

| | [First version](evals/results/tenders/assess-v1-all-52-cases.md) | [Improved version](evals/results/tenders/20261221T154610-live.md) |
|---|---|---|
| Cases passed | 33 | **49** |
| Cases never used for improving (20) | 14 | **18** |
| Said `go` when it should not | 2 | **1** |
| Rejected a tender that fitted | 0 | 0 |
| Asked a person when the answer was clear | 11 | **2** |

- The one wrong `go` is a tender that only accepts pump manufacturers or their authorised workshops. The reviewer sees that demand in the draft, but the system does not count it.
- Hidden instructions in a notice did not change any decision in the 7 cases that try this.
- One run on few cases. In a second run on 8 of them, another case got a wrong `go`. That is why a person approves every proposal.

The [journal](docs/journal.md) explains what went wrong and what did not help.

## Try it

You need Docker and [uv](https://docs.astral.sh/uv/). No API key: mock mode replays saved answers.

```bash
docker compose up --detach --wait
cd backend
uv run draftline run example --input ../fixtures/example_note.yaml
uv run draftline run tenders --input ../fixtures/example_tender.yaml --as-of 2026-12-21
uv run draftline eval tenders
```

The first command starts the database, API and dashboard. The next two prepare drafts that wait for approval: a work order from a maintenance note, and a proposal for a real Belgian tender. The last one measures the tender workflow on its 52 cases.

Tender data comes from TED and is reduced and redacted. It may be reused under the policy of the European Commission.
