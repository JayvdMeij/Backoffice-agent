# 0009. Code reads the fields and decides, the agent only reads the text

- Status: Accepted
- Date: 2026-12-21

## Context

A notice has fixed fields, such as the deadline and CPV codes, and running text in several languages. The company has clear rules about when to bid. A model can judge text, but it can also misread a date or apply a rule differently from one day to the next.

## Decision

- **Fixed fields are for code.** Country, deadline, value and CPV codes come from the XML. The agent sees them, but cannot change them. If the text says something else, the agent reports a contradiction and a person looks at it.
- **Filter first.** If the fields alone already mean `no_go` for every lot, no model is called.
- **The agent answers questions.** For each lot: is this our work, is it work we never do, do we hold the demanded papers? Each answer comes from a short list and has a source.
- **Code decides.** The answers and the rules in the company profile give `go`, `no_go` or `needs_human`.

CPV codes only reject when there is no doubt. Buyers choose them loosely, so a broader code or a code for another part of the job is not enough.

**Added on 2026-12-21, phase 3.** Buyers sometimes give the value only in the text. The agent then reports the amount with a quote. Code uses it only when the field is empty and the amount is written in that quote. A fixed field always wins.

## Alternatives

- **Let the agent propose the decision.** Less code, but the reasoning is hidden in the model, and a changed rule means a changed prompt.
- **Filter on CPV codes only.** Free, but firefighting pumps have the same code as other pumps, and construction projects often list pumps as a small part.
- **Let the agent read everything.** One path instead of two, but it costs money for tenders whose deadline has passed.

## Consequences

Every decision can be explained by its findings and tested without a model. A change to a limit does not need a new prompt or a live run.

A wrong field in the notice leads to a wrong rejection that no model looks at. Skipped tenders are therefore shown with the reason.
