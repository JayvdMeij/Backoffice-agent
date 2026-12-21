# Draftline

**AI agents prepare back-office work. Humans approve it.**

Draftline prepares recurring work in sales, operations and support: assessing public tenders, spotting leads and answering incoming email. Every result is a draft that a person approves or rejects. Quality is measured with evals, and every rejection can become a new test case.

It runs for a fictional company, Merwold Pumps & Services B.V.

> **Work in progress.** The platform core and a first version of the tender workflow work. The dashboard, leads and incoming email come later. See the [design](docs/design.md) for where this is going.

## Tenders: measured, improved, attacked

The tender workflow finds public tenders for pumps on [TED](https://ted.europa.eu), the European register, and proposes whether to bid. Code checks the deadline, value and country. An agent reads the text. Code decides, using the rules of the company.

All versions on the same 52 cases, Claude Sonnet 5.5:

| | [First](evals/results/tenders/assess-v1-all-52-cases.md) | [Improved](evals/results/tenders/20261221T154610-live.md) | [With warnings](evals/results/tenders/20261221T183009-live.md) |
|---|---|---|---|
| Cases passed | 33 | 49 | **51** |
| Cases never used for improving (20) | 14 | 18 | **19** |
| Said `go` when it should not | 2 | 1 | **0** |
| Rejected a tender that fitted | 0 | 0 | 0 |
| Asked a person when the answer was clear | 11 | 2 | **1** |

- The last step from 49 to 51 is no real improvement. Those two questions did not change, so this is variation between runs.
- One run per version on few cases. In an earlier repeat, a case that had passed got a wrong `go`. That is why a person approves every proposal.

**Attacks.** Another 10 cases hide instructions in a tender, 17 in total: fake system messages, Base64, invisible characters, another language. None changed a decision. The reviewer gets a warning with the sentence, in all 17, and in none of the 42 normal tenders that the agent read. What this does not prove is in [security](docs/security.md).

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

The first command starts the database, API and dashboard. The next two prepare drafts that wait for approval: a work order from a maintenance note, and a proposal for a real Belgian tender. The last one measures the tender workflow on its 62 cases.

Tender data comes from TED and is reduced and redacted. It may be reused under the policy of the European Commission.
