# 0010. One agent reads a tender, and code checks its evidence

- Status: Accepted
- Date: 2026-12-21

## Context

The plan mentioned three agents: one that extracts requirements, one that judges relevance and one that verifies claims. Every extra agent reads the notice again, so it costs tokens. The baseline did not show that one agent had too much to do. Its mistakes came from unclear questions, a missing fact about the company and a value we never asked for.

## Decision

- **One agent** answers all questions about a notice.
- **Code is the verifier.** A quote must be in the notice, and an amount must be in its quote. A judgement without real evidence goes to a person. A literal quote with a wrong segment id gets the right id.

## What we measured

On 2026-12-21, 8 dev cases, Claude Sonnet 5.5, same instructions. With two agents, one extracts requirements and values, the other judges each lot. The numbers are in [`evals/results/adr-0010-split.json`](../../evals/results/adr-0010-split.json).

| | One agent | Two agents |
|---|---|---|
| Cases passed | 7 of 8 | 7 of 8 |
| Input tokens | 49,858 | 72,700 (+46%) |
| Output tokens | 6,994 | 8,626 (+23%) |
| Cost | $0.170 | $0.232 (+37%) |
| Time per tender | 11.1 s | 11.1 s one after the other, 6.4 s if run at the same time |

The mistakes differ. One agent called `bad-homburg-reference-amount` a `go`, which is the dangerous kind. Two agents missed the three values of `waalwijk-value-per-lot`. In the full eval, minutes earlier, one agent had both right. So 8 cases and one run cannot show which is better, only that splitting has no clear gain for its price.

## Alternatives

- **Two agents.** Faster when they run at the same time, but nobody waits for a tender.
- **A model as verifier.** It could notice a conclusion that does not follow from a correct quote, which code cannot. In the cases that failed it would first have to notice what the first agent left out, and that is a harder question.
- **Cut long notices into pieces.** Not needed. The longest notice we saw has 117,000 characters and fits in one call.

## Consequences

One prompt to maintain and one call to pay for. The code check cannot tell whether a true quote supports the claim, and it does not notice a requirement that the agent put in the wrong list. We look at this again when more cases show mistakes of that kind.
