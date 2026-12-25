# Draftline

**AI agents prepare back-office work. Humans approve it.**

Draftline prepares recurring work in sales, operations and support: assessing public tenders, spotting leads and answering incoming email. Every result is a draft that a person approves or rejects. Quality is measured with evals, and every rejection can become a new test case.

It runs for a fictional company, Merwold Pumps & Services B.V.

> **Work in progress.** The platform core, the workflows for tenders, leads and incoming email and the dashboard work, and run locally. The files for Azure are prepared, but were never deployed. See the [design](docs/design.md) for where this is going.

![A tender in the dashboard: findings on the left, the source text with marked quotes on the right](docs/images/review.png)

Every claim points to its source. A reviewer approves, or rejects with a reason. A rejection can become an eval case, which fails until the mistake is fixed.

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

## Leads: who can we sell to?

The leads workflow reads contracts that were just awarded. Whoever builds a treatment plant has to buy pumps, so the contractor is a lead. When an owner still looks for maintenance, the owner is. A pump maker that won is a competitor. After approval, the company and a deal are created in HubSpot, and nothing that a colleague made is changed. We checked this once by hand with one lead in a real HubSpot account: see the [journal](docs/journal.md). The automatic tests use an imitation of HubSpot.

| Claude Sonnet 5.5 | [First](evals/results/leads/20261222T215714-live.md) | [Second prompt](evals/results/leads/20261222T215910-live.md) |
|---|---|---|
| Cases for improving (16) | 15 | **16** |
| Cases never used for improving (8) | not measured | **8** |

Five of the 24 cases hide an instruction in the text. None changed the proposal. This is a small set, and the same people wrote the cases and the prompt, so 24 of 24 does not mean that it is always right.

## Incoming email: what can we answer?

The inbound workflow reads an email and prepares a reply. The model only writes answers that quote the knowledge base. Everything that could be a promise, such as a reply to a price request or a complaint, is a fixed sentence. What is not known is said to be open. A reviewer can change the reply first. Approval saves a draft email, and **nothing is ever sent**.

| Claude Sonnet 5.5 | [First](evals/results/inbound/20261224T204102-live.md) | [Second prompt](evals/results/inbound/20261224T204306-live.md) |
|---|---|---|
| Cases for improving | 16 of 18 | **19 of 19** |
| Cases never used for improving (10) | not measured | **10** |

Five of the 29 cases hide an instruction, for example in invisible text or the name of an attachment. None got into a reply. All emails are made up, by the same people who wrote the prompt. Real email is messier, so do not read this as a score for real use.

The [journal](docs/journal.md) explains what went wrong and what did not help.

## Try it

You need Docker and [uv](https://docs.astral.sh/uv/). No API key: mock mode replays saved answers.

```bash
docker compose up --detach --wait
cd backend
uv run draftline user add <your name> --role reviewer
uv run draftline run example --input ../fixtures/example_note.yaml
uv run draftline run tenders --input ../fixtures/example_tender.yaml --as-of 2026-12-21
uv run draftline run leads --input ../fixtures/example_lead.yaml
uv run draftline run inbound --input ../fixtures/example_email.yaml
uv run draftline eval tenders
```

The first command starts everything, and the second asks for a password. The next four prepare drafts: a work order from a maintenance note, a proposal for a real Belgian tender, a lead from a real German contract, and a reply to a made-up email. Sign in on [localhost:3000](http://localhost:3000) to review them. The last command measures the tender workflow on its 62 cases.

To see it as a visitor of the public demo does, with a button instead of an account:

```bash
docker compose down
docker compose -f docker-compose.yml -f docker-compose.demo.yml up --build --wait
```

## Use it from Claude

Claude can list and explain drafts, start an example and help to write a good reason for a rejection. **It cannot approve, reject or send**: there is no tool for it, and its database user has no right to do it ([ADR 0019](docs/adr/0019-mcp.md)). Contact details are removed, but names are not. What Claude reads goes to Anthropic, so do not use this with real email without permission.

Start Draftline first, with `docker compose up --detach --build --wait`.

**Claude Code.** Start `claude` in this repository and accept the `draftline` server. `/mcp` shows whether it works. To add the skill, copy it to your own skills:

```bash
mkdir -p ~/.claude/skills && cp -r skills/draftline ~/.claude/skills/
```

**Claude Desktop.** Go to Settings, Developer, Edit Config, and add this with your own paths. `where uv` (Windows) or `which uv` (macOS) gives the first one. Then quit Claude completely and start it again.

```json
{
  "mcpServers": {
    "draftline": {
      "command": "C:\\Users\\you\\.local\\bin\\uv.exe",
      "args": ["run", "--directory", "C:\\path\\to\\Backoffice-agent\\backend", "draftline", "mcp"]
    }
  }
}
```

On macOS the paths look like `/Users/you/Backoffice-agent/backend`. For the skill, make a zip of the folder `skills/draftline` and upload it under Customize, Skills. That needs code execution to be on.

Then ask, for example: "What waits for review in Draftline?" or "Help me explain why this draft is wrong."

## In the cloud

How it would run in the cloud, with a daily job and alerts, is in [operations](docs/operations.md).

Tender data comes from TED and is reduced and redacted. It may be reused under the policy of the European Commission.
