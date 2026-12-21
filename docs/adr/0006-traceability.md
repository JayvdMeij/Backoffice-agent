# 0006. Claims point to a segment and a literal quote

- Status: Accepted
- Date: 2026-12-21

## Context

A reviewer must be able to check every claim about a tender. The output must also fit a fixed schema, because code calculates the decision from it. On the Claude API, built-in citations cannot be combined with structured outputs.

## Decision

Split the notice into numbered segments. The model returns structured output in which every claim has a `segment_id` and a literal `quote`. Code checks that the quote really is in that segment.

## Alternatives

- **"Get structured data with citations", the route Anthropic documents.** The model answers with one `field: value` line per field, using built-in citations, and our code parses the lines.
  - For: citations always point to a valid place in the source, the quoted text does not count as output tokens, and a citation can point to our own text blocks, which fits the segments.
  - Against: no schema guarantee. The API guarantees neither a value nor a citation for each field, so our code has to check both. Nested data, such as requirements per lot, is awkward as single lines.
- **Two calls: extract first, then cite.** Uses both features, but costs more and the two answers can disagree.
- **Fetch the full tender documents as well.** More complete, but it means opening links from untrusted content.

## What we measured

On 2026-12-21 both routes answered the same questions about 6 dev cases, with Claude Sonnet 5.5. The numbers are in [`evals/results/adr-0006-sources.json`](../../evals/results/adr-0006-sources.json).

| | Literal quotes | Built-in citations |
|---|---|---|
| Claims | 70 | 75 |
| Claims without a source | 10 | 17 |
| Sources that do not match the text | 0 of 68 | 0 of 67, guaranteed by the API |
| Lines our code could not read | not possible | 2 |
| Decision equal to the label | 4 of 6 | 3 of 6 |
| Cost | $0.147 | $0.109 |

Literal quotes won. The risk we worried about, misquoting, did not show up. The schema saves a parser and gives nested data for each lot. A claim without a source is allowed when something is absent, for example when no certificate is demanded.

The comparison has limits. Six cases are few. The citations route was not asked for a reason for each judgement, so part of its lower cost comes from a shorter answer.

## Consequences

Quotes cost output tokens, and the model can misquote. The eval checks every quote against its segment. If misquotes appear with another model or longer notices, we look at this again. A correct quote still does not prove that the claim follows from it; that needs evals and possibly a verifier step.

Source: [Citations, Claude API docs](https://platform.claude.com/docs/en/build-with-claude/citations).
