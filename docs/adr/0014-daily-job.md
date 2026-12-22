# 0014. The daily job does every input once, within a limit per day and month

- Status: Accepted
- Date: 2026-12-22

## Context

`fetch_inputs` of the tender workflow looks back 30 days, so that a day without a run loses nothing. Run every day, it would make and pay for the same drafts each time. The cost limit only covered one command, and one failing notice stopped all others.

## Decision

- **Recognise input by its hash.** Every run saves a hash of its input. A live run that succeeded is not repeated. After 3 failures we stop trying.
- **Not every failure is an attempt.** No credit, a refused key or a reached limit say nothing about the input. They stop the round, and the input is tried again later.
- **Limits come from the database.** Before a round we add up what live runs cost today and this month, in UTC. What is left becomes the budget of the round, which works as in [ADR 0008](0008-cost-limit-and-refusals.md). Jay set it to $0.50 per day and $2 per month.
- **Every round is saved**, also when TED does not answer and there is no run to look at.
- **One round at a time**, with a lock in the database that disappears when the process dies.

## Alternatives

- **Only look at yesterday.** Simple, but a day on which the job fails is lost.
- **Let each workflow remember what it did.** Then every new workflow has to solve this again. Now the workflow interface did not change.
- **Retry forever.** One notice that always fails would cost money every day.

## Consequences

A corrected tender has a new number, so it becomes a new draft. The old one stays in the queue.

If the input model of a workflow gets a new field with a value, the hash changes and recent input is done again once.

A process that is killed during a call to the model does not save what that call cost. The spending limit in the Anthropic Console stays the final safety net.
