# 0003. Messages API through one wrapper, with fixed steps

- Status: Accepted
- Date: 2026-12-21

## Context

Every workflow calls an LLM. We need retries, cost limits, traces and a mock mode everywhere. The order of the steps in each workflow is known in advance.

## Decision

Use the Claude Messages API through the official Python SDK, behind one wrapper in `core/`. Code decides which step runs next. Models return structured output that Pydantic validates. The model name comes from config.

## Alternatives

- **An agent framework.** Gives a loop and integrations, but adds a layer between us and the calls we want to measure.
- **Claude Managed Agents.** Anthropic hosts the loop and a sandbox. Useful for open-ended work. Our steps are fixed and need no sandbox.
- **Direct SDK calls per workflow.** Less code at first, but limits and traces would be easy to forget.

## Consequences

Each step can be tested and priced separately. We maintain the wrapper ourselves. If a workflow ever needs open-ended research, we reconsider this for that workflow only.
