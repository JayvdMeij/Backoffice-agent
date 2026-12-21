# 0006. Claims point to a segment and a literal quote

- Status: Proposed, to be decided in phase 2
- Date: 2026-12-21

## Context

A reviewer must be able to check every claim about a tender. The output must also fit a fixed schema, because code calculates the decision from it. On the Claude API, built-in citations cannot be combined with structured outputs.

## Proposal

Split the notice into numbered segments. The model returns structured output in which every claim has a `segment_id` and a literal `quote`. Code checks that the quote really is in that segment.

## Alternatives

- **"Get structured data with citations", the route Anthropic documents.** The model answers with one `field: value` line per field, using built-in citations, and our code parses the lines.
  - For: citations always point to a valid place in the source, the quoted text does not count as output tokens, and a citation can point to our own text blocks, which fits the segments.
  - Against: no schema guarantee. The API guarantees neither a value nor a citation for each field, so our code has to check both. Nested data, such as requirements per lot, is awkward as single lines.
- **Two calls: extract first, then cite.** Uses both features, but costs more and the two answers can disagree.
- **Fetch the full tender documents as well.** More complete, but it means opening links from untrusted content.

## How we decide

In phase 2 we run the proposal and the documented Anthropic route on a few cases. We compare correct quotes, missing fields, tokens and the amount of parsing code. The result and the final status go here.

## Consequences

With the proposal, quotes cost output tokens and the model can misquote. The check in code turns a misquote into a visible error. A correct quote still does not prove that the claim follows from it; that needs evals and possibly a verifier step.

Source: [Citations, Claude API docs](https://platform.claude.com/docs/en/build-with-claude/citations).
