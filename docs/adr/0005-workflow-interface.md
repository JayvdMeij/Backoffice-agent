# 0005. Workflows share an interface and register by folder

- Status: Accepted
- Date: 2026-12-21

## Context

There will be three workflows, and adding one should not require changes to the core.

## Decision

Each workflow is a folder that implements one interface: where input comes from, which agents run, the schemas, the tools they may use, how a draft is shown, what happens after approval and how it is scored. The core finds workflows by folder. The interface is described in [design.md](../design.md).

## Alternatives

- **A script per workflow.** Fast for the first one, but approval, tracing and evals would be built three times.
- **One general agent with many tools.** Flexible, but harder to limit, test and explain.

## Consequences

Approval, traces and evals work for each new workflow. The interface is designed with one workflow in mind, so it may be wrong. The leads workflow is the real test: a change to the core at that point goes into the journal.

**Added on 2026-12-22, phase 7.** The interface held for everything up to and including the action. Looking at the result later was missing. That is now an optional second interface, see [ADR 0016](0016-follow-up.md).
