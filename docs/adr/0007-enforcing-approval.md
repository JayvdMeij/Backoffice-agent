# 0007. Four layers make sure nothing leaves without approval

- Status: Accepted
- Date: 2026-12-21

## Context

An agent reads untrusted text, so it can be tricked, and our own code can have bugs. "Nothing leaves without approval" has to survive one mistake in either.

## Decision

1. **Nothing to misuse.** `run` gets a context without outward actions. Only `execute` gets an `ActionContext`.
2. **A type that asks for approval.** `execute` takes an `ApprovedDraft`. The approval queue is the only code that creates one.
3. **A check at the moment of execution.** The queue locks the draft, reads its status again and compares the content with the stored hash.
4. **Rules in the database.** Triggers refuse an execution without an approved draft, a change to the content of a draft and a change to a decision. A rejection needs a reason.

Each draft can be executed once. The execution is saved as `started` before the action runs. If the process stops halfway, it stays `started` and a person has to look. We do not retry, because the action may already have happened.

Only a reviewer can decide. There is no command or endpoint for it yet: without a login we cannot prove who approved something.

## Alternatives

- **A check in application code only.** Less work, but one forgotten check is enough to send something.
- **An approve command in the CLI.** Handy now, but anyone could type any name.
- **Retry failed actions automatically.** Fine for actions that can safely run twice. We cannot assume that for every workflow.

## Consequences

Tests attack each layer separately, including with plain SQL. The database rules live in migrations, so changing them needs a review.

Limits: Python cannot fully prevent code from creating an `ApprovedDraft` or from opening its own connection inside `run`. Someone who owns the database can switch the triggers off. The live version should therefore use a database user that is not the owner of the tables.

**Added on 2026-12-22, phase 6.** It does now, and so does `docker compose`. See [ADR 0013](0013-hosting.md).

**Added on 2026-12-24, phase 8.** A reviewer can change a text while approving. The draft stays as it was, and the new text is a part of the decision. See [ADR 0018](0018-edit-before-approval.md).
