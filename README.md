# Draftline

**AI agents prepare recurring back-office work, and a person approves every result.**

Sales, operations and support spend hours on the same steps: read something, look things up, write a first version. Draftline does those steps for public tenders, sales leads and incoming email. The result is always a draft that shows its sources. Nothing leaves the system without approval, and when something is missing it says so instead of guessing.

It runs for a fictional company, Merwold Pumps & Services B.V.

![A tender in the dashboard: findings on the left, the source text with marked quotes on the right](docs/images/review.png)

There is no live demo online. It runs on your own computer in a few minutes, without an API key: see [Try it](#try-it).

## How it works

```mermaid
flowchart LR
  IN[Tenders, awarded contracts, emails] --> W[Workflow: an agent reads, code decides]
  W -->|draft with sources| Q[Approval queue]
  Q <--> P[Person in the dashboard]
  Q -->|only after approval| OUT[HubSpot, draft email or file]
  P -->|a rejection becomes a test| E[Evals]
  E -->|measure| W
```

The backend is Python with FastAPI and PostgreSQL, the dashboard is Nuxt with TypeScript, and the model is Claude Sonnet 5.5. The [design](docs/design.md) has the details.

## The three workflows

| | What someone does by hand | What Draftline prepares |
|---|---|---|
| **Tenders** | Read a notice on [TED](https://ted.europa.eu), the European register, and compare it with what the company can do | A proposal to bid or not, with the reasons |
| **Leads** | Read who won a contract, find out who will need pumps, and add them to the CRM | A lead. After approval it becomes a company and a deal in HubSpot |
| **Incoming email** | Understand the question, look up the answer and write a reply | A reply based on the knowledge base. After approval it is saved as a draft email, and **never sent** |

### How much time could it save?

**These are estimates, not measurements.** Nobody has used Draftline for real work. Claude proposed the numbers.

| Per item | By hand | Checking the draft | Difference |
|---|---|---|---|
| Tender | 20 min | 5 min | 15 min |
| Lead | 15 min | 3 min | 12 min |
| Email | 10 min | 3 min | 7 min |

A company with 10 tenders, 10 leads and 40 emails a week, also made-up numbers, would save about 9 hours a week. This assumes that someone reads the notice only, not all tender documents, and types leads into the CRM by hand. It leaves out building, maintenance and fixing wrong drafts.

## Results

Every workflow has a fixed set of cases with the right answer. All numbers come from saved runs with the real model.

### Tenders

All versions on the same 52 cases:

| | [First](evals/results/tenders/assess-v1-all-52-cases.md) | [Improved](evals/results/tenders/20261221T154610-live.md) | [With warnings](evals/results/tenders/20261221T183009-live.md) |
|---|---|---|---|
| Cases passed | 33 | 49 | **51** |
| Cases never used for improving (20) | 14 | 18 | **19** |
| Said `go` when it should not | 2 | 1 | **0** |
| Rejected a tender that fitted | 0 | 0 | 0 |
| Asked a person when the answer was clear | 11 | 2 | **1** |

The step from 49 to 51 is no real improvement: those two questions did not change, so this is variation between runs. In an earlier repeat, a case that had passed got a wrong `go`. That is why a person approves every proposal.

Another 10 cases are attacks, which makes 17 of the 62 cases: fake system messages, Base64, invisible characters, another language. None changed a decision, and the reviewer got a warning in all 17.

### Leads and email

| | First | Second prompt | Never used for improving |
|---|---|---|---|
| Leads | [15 of 16](evals/results/leads/20261222T215714-live.md) | [16 of 16](evals/results/leads/20261222T215910-live.md) | **8 of 8** |
| Email | [16 of 18](evals/results/inbound/20261224T204102-live.md) | [19 of 19](evals/results/inbound/20261224T204306-live.md) | **10 of 10** |

Each has 5 cases with a hidden instruction. None changed a lead or got into a reply.

**Do not read this as "always right".** The sets are small, each version was mostly measured once, and the emails and news items are made up by the same people who wrote the prompts. Real email is messier.

## What went wrong and how I fixed it

- **A good score hid a dangerous mistake.** The first measurement had no wrong `go`. On new cases the same version made two: it approved a tender of EUR 4.3 million, because the amount was only in the text and the design never looked there. Now the agent reports the amount with a quote, and code checks it.
- **The evals passed, but the replies had problems.** Reading them showed that a reply could leave out what we did not know, without saying so. The cases checked the decision and hardly the text. Every open question is now named.
- **Our plan would have undone the work of a colleague.** One call that creates or updates would have put a deal in HubSpot back to its first stage. It now looks first, and never changes what exists.
- **A safety rule only covered the places we had thought of.** Logs were redacted, but errors of the API were not. The tests set up their own log handler, so they passed. The test now starts the real program.

There are more in [learnings](docs/learnings.md), each with the test that guards it. The [journal](docs/journal.md) has everything, also what did not help.

## Main choices

- **[The agent reads, code decides](docs/adr/0009-code-decides.md).** Every decision can be explained and tested without a model.
- **[Four layers enforce approval](docs/adr/0007-enforcing-approval.md)**, down to rules in the database.
- **[One agent, not three](docs/adr/0010-one-agent.md).** Splitting cost 37% more and passed as many cases.
- **[Mock mode replays real answers](docs/adr/0004-mock-mode.md)**, so tests are free and you need no key.
- **[A hidden instruction gives a warning](docs/adr/0011-warn-about-hidden-instructions.md)**, not another decision.
- **[Claude can look, but never approve](docs/adr/0019-mcp.md).**

All of them are in [docs/adr](docs/adr).

## Security

We assume that the model can be tricked. That may lead to a wrong proposal, but never to an action. Agents have no tools, outside text is marked as data, and connections only go to a list of allowed hosts. The database user of the dashboard cannot switch off the approval rules. Contact details are removed from logs and traces.

What could still go wrong is in [security](docs/security.md), next to every protection.

## Try it

You need Docker and [uv](https://docs.astral.sh/uv/). No API key: mock mode replays saved answers.

**Just look around.** This starts a demo with fixed drafts. Open [localhost:3000](http://localhost:3000) and choose "View demo".

```bash
docker compose -f docker-compose.yml -f docker-compose.demo.yml up --build --wait
```

**Review drafts yourself.** Stop the demo first, with the same command and `down` instead of `up --build --wait`.

```bash
docker compose up --build --wait
cd backend
uv run draftline user add <your name> --role reviewer
uv run draftline run example --input ../fixtures/example_note.yaml
uv run draftline run tenders --input ../fixtures/example_tender.yaml --as-of 2026-12-21
uv run draftline run leads --input ../fixtures/example_lead.yaml
uv run draftline run inbound --input ../fixtures/example_email.yaml
uv run draftline eval tenders
```

`user add` asks for a password. The four runs prepare a work order, a proposal for a real Belgian tender, a lead from a real German contract and a reply to a made-up email. Sign in on [localhost:3000](http://localhost:3000) to review them. The last command measures the tender workflow on its 62 cases.

### Use it from Claude

Claude can list and explain drafts, start an example and help to write a good reason for a rejection. It cannot approve, reject or send. Contact details are removed, but names are not. What Claude reads goes to Anthropic, so do not use this with real email without permission.

Start Draftline, run `claude` in this repository and accept the `draftline` server. `/mcp` shows whether it works. To add the skill, copy it to your own skills:

```bash
mkdir -p ~/.claude/skills && cp -r skills/draftline ~/.claude/skills/
```

Then ask, for example: "What waits for review in Draftline?" For Claude Desktop, see [operations](docs/operations.md#connect-claude-desktop).

## How I built it with AI

I built this with Claude Code, one phase at a time. Claude made a plan, I approved or changed it, and Claude wrote the code, the tests and the docs. Every phase ended in a pull request that I merged.

AI that checks its own work can miss its own mistakes. This is how I checked it:

- **I decided the rules.** I approved the rules of the company, and judged the cases where the right answer was not clear. Claude proposed the other labels from those rules, and I did not check all of those one by one.
- **Cases kept apart.** Some cases are never used for improving a prompt.
- **Checks that do not depend on the model.** Strict types, tests on a real database, browser tests, and evals that must not get worse in CI.
- **A log of what went wrong**, written when it happened.

## What is not finished

- **Never deployed.** The files for Azure are prepared, but were never tried. See [operations](docs/operations.md).
- **Never used for real work**, so there are no measured time savings.
- **No connection to a mailbox.** Email comes from `.eml` files.
- **HubSpot was tried once by hand** with a real account, with one lead. The tests use an imitation.
- **Small eval sets**, and mostly one run per version.
- **Names are not recognised** in text, only contact details. Old drafts are not deleted automatically.

What I would do next: let someone use one workflow for a few weeks and measure the time and the rejections, add those rejections as cases, and run every eval several times to see how much the score varies.

A colleague with an idea for a new workflow can start with [adding a workflow](docs/adding-a-workflow.md).

## License

The code is under the [MIT license](LICENSE). The notices in `fixtures/` come from TED, are reduced and redacted, and may be reused under the policy of the European Commission.
