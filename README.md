# Draftline

**AI agents prepare back-office work. Humans approve it.**

Draftline prepares recurring work in sales, operations and support: assessing public tenders, spotting leads and answering incoming email. Every result is a draft that a person approves or rejects. Quality is measured with evals, and every rejection can become a new test case.

It runs for a fictional company, Merwold Pumps & Services B.V.

> **Work in progress.** The platform core works, with a small example workflow on top. The first real workflow, public tenders, comes next. See the [design](docs/design.md) for where this is going.

## Try it

You need Docker and [uv](https://docs.astral.sh/uv/). No API key: mock mode replays saved answers.

```bash
docker compose up --detach --wait
cd backend
uv run draftline run example --input ../fixtures/example_note.yaml
uv run draftline eval example
```

The first command starts the database, API and dashboard. The third turns a maintenance note into a draft work order that waits for approval. The last one measures the example workflow on five cases.
