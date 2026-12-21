# 0008. Reserve the maximum cost up front, and no fallback model

- Status: Accepted
- Date: 2026-12-21

## Context

Live runs cost money, and evals run several calls at the same time. A limit that is only checked afterwards can be passed by all of them at once. Claude can also decline a request. The API can then hand it to another model.

## Decision

**Cost limit.** Before each live call we reserve the most it can cost: the counted input tokens plus a margin, and the full `max_tokens` as output. If that does not fit, the call is not made. After the call we book the real cost. If the outcome is unknown, for example after a timeout, we book the full reservation. A call waits while others still hold a reservation, because they usually turn out cheaper.

**No fallback.** A refusal is a separate, visible error. In an eval it counts as a failed case.

## Alternatives

- **Check the total after each call.** Simpler, but it can go over the limit.
- **Use the fallback option of the API.** Gives an answer more often. An eval would then measure two models without showing it, and the Batch API does not support it.

## Consequences

A budget must be a bit larger than the expected cost, because the last call still needs room for its maximum.

The limit is not perfect: the SDK retries after a dropped connection, and an earlier attempt may have been billed. The spending limit in the Anthropic Console stays the final safety net.

If refusals turn out to happen on normal tenders, we reconsider the fallback for production runs, with the answering model in the trace.
