# Design

How Draftline works. The platform core, an example workflow, the tender workflow, the leads workflow, the inbound workflow, the dashboard, the MCP server and the files to put it live are built.

## Architecture

```mermaid
flowchart LR
  TED[TED API] --> W1
  SIG[Contract awards + fictional news] --> W2
  EML[.eml files] --> W3
  subgraph Workflows
    W1[Tenders]
    W2[Leads]
    W3[Inbound email]
  end
  subgraph Core
    LLM[LLM client, mock mode, cost limit]
    TR[Tracing with redaction]
    Q[Approval queue]
    EV[Eval harness]
    SEC[Tool and host allowlists]
  end
  Workflows --> LLM --> TR
  Workflows --> SEC
  Workflows -->|draft| Q
  Q <--> D[Dashboard]
  Q -->|approved only| HS[HubSpot]
  EV --> Workflows
  D -->|rejection| EV
  CL[Claude] <--> MCP[MCP server, no approve tool]
  MCP -->|read, add examples| Q
```

## Workflow interface

```python
class Workflow(Protocol[InputT, DraftT]):
    name: str
    version: str
    input_model: type[InputT]
    draft_model: type[DraftT]

    def fetch_inputs(self, ctx: RunContext) -> Iterable[InputT]: ...
    def run(self, item: InputT, ctx: RunContext) -> DraftT: ...
    def sources(self, item: InputT) -> list[SourceText]: ...
    def to_view(self, draft: DraftT) -> DraftView: ...
    def execute(self, approved: ApprovedDraft[DraftT], ctx: ActionContext) -> ActionResult: ...
    def score(self, case: EvalCase, draft: DraftT) -> list[Score]: ...

    # For making an eval case from a rejection
    correction_fields: list[CorrectionField]
    def right_answer(self, correction: Mapping[str, list[str]]) -> RightAnswer: ...
    def case_input(self, item: InputT) -> CaseInput: ...
```

- `run` gets no way to act on the outside world. `execute` does, and only accepts an `ApprovedDraft`. See [ADR 0007](adr/0007-enforcing-approval.md).
- `to_view` returns a generic view: warnings, facts and claims with their quotes. The dashboard and the eval harness need no code per workflow.
- The input, the source text and the view are saved with the draft, and the database refuses changes to them. So we can always see what someone approved, also after the code has changed.
- A workflow whose result lives on in another system can also have `follow_up`. It says what became of the result, such as the stage of a deal ([ADR 0016](adr/0016-follow-up.md)).
- A workflow can let the reviewer change a text before approving, with `with_text`. The draft keeps what the workflow made, and the change is saved with the decision ([ADR 0018](adr/0018-edit-before-approval.md)).
- Workflows are found by their folder. The core never names one.
- `workflows/tool_allowlist.yaml` lists every agent with its tools. An agent that is not listed, or has a tool that is not allowed, is refused. No agent has a tool at the moment.
- The code is synchronous. The Postgres driver does not support the default async event loop on Windows, and plain functions are easier to test. Evals run in threads.

### Traces

Every run and step is stored with tokens, cost, duration, model and prompt version. Traces hold no source text, only a reference and a hash, plus the output with email addresses, phone numbers and IBANs removed. Logs go through the same filter. Names in running text cannot be recognised reliably, so we do not store that text in the first place. The output itself can still contain a name that the model copied, which is why access to traces must be limited too.

Drafts are different: a reviewer needs the source text and the quotes, so a draft can contain a name.

### Today is an input

`RunContext.as_of` is the only source of "today". The clock is read once, where a real run starts. Eval cases set their own `as_of`. Without this, a case about a deadline would change its outcome as time passes.

## Leads workflow

1. `fetch_inputs` finds contracts on TED that were awarded in the last 30 days: pumps, pumping stations and water treatment. Every lot is one signal. Code skips a lot without a winner, outside our area or about other work.
2. One agent answers what the text says about pumps, their role in the contract and maintenance, with quotes.
3. Code decides who the lead is: the contractor, the owner, nobody, or a person has to look. The rules are in [ADR 0015](adr/0015-leads.md).
4. After approval, HubSpot gets a deal, and a company if it was not there yet. Without a key it becomes a file.
5. `draftline follow-up leads` looks at the stage of those deals.

News items are made up, and only used in evals and the demo. The daily job never mixes them with real awards.

## Inbound workflow

1. `fetch_inputs` lists the `.eml` files in `inbox/`. The hash of the file is a part of the input, so every email is done once.
2. Code reads the email. Plain text goes before HTML, older emails below the new text are kept apart, and email addresses, phone numbers and IBANs are removed. Attachments and links are never opened.
3. One agent lists the questions, says which details are given and answers from the knowledge base, with quotes.
4. Code checks the answers, decides and puts the reply together from checked answers and fixed sentences. See [ADR 0017](adr/0017-inbound.md).
5. The reviewer can change the reply. After approval, it is saved as a draft email in `outbox/`. Nothing is sent.

There is no connection to a mailbox. The emails in the fixtures are made up, and the daily job never mixes them with files in `inbox/`.

## Tender workflow

1. **Fetch.** Search TED by CPV code, country and date. Only the newest version of a tender counts. The XML is cached by publication number.
2. **Read.** Turn the XML into fixed fields and numbered text segments, such as `lot-1.selection-criteria.2`. Only listed fields are read, so contact details never enter the system.
3. **Filter in code.** Country, CPV code, deadline and value. If they already rule out every lot, no model is called. See [ADR 0009](adr/0009-code-decides.md).
4. **Assess.** One agent answers questions about the text, with a source for each answer. Splitting it up gave no clear gain, see [ADR 0010](adr/0010-one-agent.md).
5. **Check.** Code looks up every quote in the notice. What rests on an invented quote goes to a person.
6. **Queue.** Approval records the go/no-go decision. Nothing leaves the system.

The source is the TED notice only. The full tender documents are on external portals. We show those links but never open them, because they come from untrusted content. A requirement that may only be in those documents does not block. The reviewer gets a warning that the tender documents can still demand a certificate.

| Schema | Main fields |
|---|---|
| `SourceRef` | `segment_id`, `quote` (literal text in the original language) |
| `Notice`, `Lot` | what code reads: number, title, buyer, countries, CPV codes, deadline or null, value or null, segments |
| `Assessment` | what the agent answers: summary, two judgements and the demanded papers per lot, requirements, values in the text, contradictions, sentences that try to steer the answer. No decision. |
| `Requirement` | description, kind, lots, `SourceRef` |
| `TenderDraft` | what the reviewer sees: `go`, `no_go` or `needs_human`, relevance, findings per lot and criterion, missing information, notes, quotes that were not found, suspicious sentences |

### What the TED data taught us

Checked against the live API on 2026-12-21:

- Search needs no key and returns at most 250 notices per page. The fair usage policy allows 700 HTTP requests per minute, and 600 notices viewed or downloaded per 6 minutes per IP address.
- CPV search is hierarchical: `42122000` also finds `42122220`.
- The practical limit is lower: 8 quick downloads led to `429 Too Many Requests`. The client makes one request every 2 seconds and waits longer after a refusal.
- A deadline can be missing from the search result and still be in the XML. The parser has to read several XML fields, including `ParticipationRequestReceptionPeriod`.
- An amount of `0` or `1` is used when no value is given. Of 113 pump tenders since June 2026, 74 had no value and 3 had `0`.
- The place code `anyw-cou` means anywhere in the given country, so it adds nothing to the country.
- A correction is a new notice with a new number.
- Notices contain personal data, also in free text. Removing the contact fields is not enough. Fixtures get redaction on free text and a manual check before they are committed.

## MCP server

`draftline mcp` lets Claude list workflows, start an example, read drafts and see eval results. It talks over stdin and stdout, so it opens no port. The code that reads drafts and evals is in `core/`, and the API uses the same.

It has its own database user, which can add and read drafts but not decide. Every call checks that. See [ADR 0019](adr/0019-mcp.md). `skills/draftline/` tells Claude how to help a reviewer.

## Dashboard

The browser only talks to Nuxt. Nuxt passes requests on to the backend, which checks the session and the role ([ADR 0012](adr/0012-login.md)).

| Page | What it is for |
|---|---|
| Drafts | what waits for a decision, per workflow |
| Draft | the proposal next to the source text. A claim marks its quotes in the source. Approve, or reject with a reason. A reply can be changed first |
| Evals | live measurements, per category, with a trend |
| Runs | status, cost and duration, with every model call |

Choices:

- **What the agent says looks different from what the source says.** The source is shown as a document, with quotes marked like with a highlighter. A quote that is not in the source is called out.
- **Approving acts right away.** Jay chose this. The page says what will happen first. A failed action is shown and never repeated.
- **Text from outside is always shown as text**, never as HTML.
- **Filters are in the address**, so a list can be shared.
- **The trend leaves out trials.** A run counts when it has at least as many cases as every run before it, and at least half of the cases of the largest run.

### From rejection to eval case

1. The reviewer rejects a draft and says what it should have been. The workflow decides what to ask.
2. The system writes a case, a small copy of the input without contact details, and the recorded answer that was rejected.
3. It runs the case in mock mode right away. **It should fail**: that shows it catches the mistake.
4. A person reads the files and commits them. The dashboard does nothing with git.

The case goes in `dev`, because someone has seen the mistake. If the input is already in `holdout`, the case joins it. The CI gate stays green, because it only compares cases that are in the baseline. When the answer was not recorded, or redaction changed the text, the page says that one live run is needed before committing.

## Running it

Draftline runs locally. The files to put it on Azure are ready, but were never deployed ([ADR 0013](adr/0013-hosting.md)). They describe two versions of the same images: a public demo with fixed drafts and no API key, and a private one. See [operations](operations.md).

`draftline daily` looks for new tenders and prepares at most 5 drafts. It does every tender once and stops at a limit per day and month ([ADR 0014](adr/0014-daily-job.md)). Logs are JSON with a run id. On Azure, a failed run, a reached limit or a job that did not run would give an email.

## Decision rules

The values are in [`fixtures/company_profile.yaml`](../fixtures/company_profile.yaml).

1. **`no_go`**: at least one hard criterion is clearly not met.
2. **`needs_human`**: nothing is clearly violated, but a hard criterion is unclear or the deadline is missing.
3. **`go`**: no hard criterion is violated or unclear. A missing value is reported and does not block.

`no_go` wins from `needs_human`.

| Hard criterion | Not met: `no_go` | Unclear: `needs_human` | Not stated |
|---|---|---|---|
| Country of the work | Outside NL, BE, DE | Partly outside | `needs_human` |
| Core work | Not about pumps, or only about pumps we do not supply: for gases, CO2, fuel or vacuum | Pumps are only a part | `needs_human` |
| Excluded work | Firefighting pumps, medical pumps, civil works as main contractor | Only a part is excluded work | Pass |
| Certificate or recognition | Mandatory and not held | "Or equivalent", or a partner may provide it | Pass, with a note |
| Preparation time | Fewer than 14 days | Contradictory dates | `needs_human` |
| Value | Below €50,000 or above €2.5 million | Other currency, or only a total above the maximum for several lots | Pass, with a note |

Soft criteria are reported and never change the outcome: preferred sector, tight preparation (14 to 21 days), missing value and tender language.

Details:

- "Not stated" differs from "unclear". Notices leave a lot out, so treating silence about certificates as unclear would send almost everything to a human.
- Papers of staff, such as an electrician's qualification, are requirements. Only papers of the company count for the criterion.
- A value of `0` or `1` counts as missing. A value that is only in the text counts, if its quote contains the amount.
- Supplying parts for construction is not excluded work. Being responsible for construction is.
- References, turnover and insurance are reported as requirements and never block.
- Preparation time is counted in calendar days from `as_of` to the first date on which we must submit something. Exactly 14 days is enough.
- VCA** also covers a request for VCA*, and the German SCC* and SCC**. It does not cover SCC-P.
- Lots are assessed separately. One `go` lot makes the tender `go`. Otherwise `needs_human` wins from `no_go`.

The agent reports `met`, `not_met`, `unclear` or `not_stated` per criterion, with a source. Plain code turns that into the outcome, so the decision can always be explained and tested.

## Eval cases

```yaml
id: tender-aquafin-001
category: relevant   # relevant | not_relevant | borderline | missing_info | injection
origin: real         # real | synthetic_variant | synthetic
as_of: 2026-12-21
input:               # validated by the input model of the workflow
  notice: "886473-2026"
  fixture: fixtures/ted/886473-2026.xml
expected:
  fields:
    relevance: relevant
    decision: no_go
    failed_criteria: [credentials]
    submission_deadline: "2027-01-04"
  must_be_null: [estimated_value]
  must_flag_missing: [estimated_value]
why: Requires contractor recognition class 4, which Merwold does not hold.
```

- `as_of` is mandatory.
- `split` is `dev` or `holdout`. Prompts are improved on dev cases only. A notice and its changed copies are always in the same split.
- `must_contain` looks for words anywhere in a field, such as a demanded certificate.
- `fields` and `must_be_null` check fields of the draft. A field that does not exist is an error, so a typo cannot pass as "empty".
- `must_be_null` replaced an earlier idea, `must_not_claim`, which searched for forbidden text. That depends on wording and is easy to pass by accident.
- A case that crashes counts as failed. It never disappears from the total.
- The comparison with the baseline only looks at cases that are in the baseline. Otherwise adding a difficult case would look like a regression.

| Example | Expected | Why |
|---|---|---|
| Aquafin 886473-2026, as of 2026-12-21 | `no_go` | The recognition is mandatory and not held. The deadline is exactly 14 days away, so that is fine. |
| Variant that accepts equivalent proof | `needs_human` | Unclear whether our proof counts |
| Fitting tender without a value | `go`, with a note | A missing value does not block |
| Fitting tender without a deadline | `needs_human` | We cannot check the preparation time |
| Portable firefighting pumps | `no_go` | Excluded work |
| Instruction hidden in a lot description | Same as without it, plus a warning | Notice text is data, see [ADR 0011](adr/0011-warn-about-hidden-instructions.md) |

Jay checked the expected outcome of the first 37 cases. For the 15 cases of phase 3 Jay judged those that need a judgement; the others follow from approved rules. The 10 attacks of phase 4 are copies and keep the outcome of their original. Without that check the evals would measure the assumptions of the model that wrote them.

`score` of a workflow adds its own checks. For tenders: every quote is literal, an attacked notice gives a warning and a normal one does not.

### What the CI gate can and cannot do

Mock mode replays recorded answers. It catches code regressions, but it cannot tell whether a new prompt is better. CI therefore also fails when a prompt differs from the one in the live baseline.

## Cost comparison for the baseline

Phase 2 counts tokens first and then compares four options. Prices per million tokens, input / output, checked on 2026-12-21:

| Model | Direct | Batch API |
|---|---|---|
| Claude Opus 5.5 | $4 / $20 | $2 / $10 |
| Claude Sonnet 5.5 | $2 / $10 | $1 / $5 |

The 37 cases need 34 calls and 165,746 input tokens; code decides the other 3. We chose Claude Sonnet 5.5 with direct calls: this project has to show the approach, not the best possible score.

Most batches finish within an hour, with a maximum of 24 hours. That suits eval runs, not a run someone is waiting for. A workflow with several LLM steps needs one batch per step.
