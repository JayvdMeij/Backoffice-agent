# 0004. Mock mode replays recorded answers

- Status: Accepted
- Date: 2026-12-21

## Context

Tests and CI must be free and give the same result every time. Someone who clones the repository should be able to run it without an API key.

## Decision

Mock mode replays answers recorded from live runs. The key is a hash of the prompt, input, output schema and model. Without a matching recording the run fails with a clear message. It never falls back to a live call.

## Alternatives

- **Handwritten answers.** Quick, but they show what we expect, not what a model does.
- **Always live.** Realistic, but it costs money and results vary.

## Consequences

A changed prompt needs a new recording, which costs one live run. Mock mode catches code regressions, not worse prompts. CI therefore also needs to require a saved live run when a prompt changes. Recordings must not contain personal data.
