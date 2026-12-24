# 0018. A change by the reviewer is a part of the decision

- Status: Accepted
- Date: 2026-12-24

## Context

A proposed reply is often almost right. Without a way to change it, a reviewer has to reject a good draft for one sentence, or change the file afterwards, where nobody can see it. But [ADR 0007](0007-enforcing-approval.md) rests on a draft that never changes.

## Decision

**The draft still never changes.** The text of the reviewer is saved in its own column, at the moment of approval, together with who decided and when. The action uses that text.

- **The database enforces it.** The column can only be filled by an approval, and is final after that. This is a rule on the table, so our own code cannot get around it either.
- **A workflow has to offer it.** `Editable` is an optional part of the interface, and the draft itself shows which text can be changed. Everything else, such as the address of the customer, stays as it was. Only inbound email has it now.
- **The same text is not a change.** Extra spaces and line breaks at the ends do not count.
- **The screen shows both texts** after the approval, and says that the new one was not checked against the sources.

## Alternatives

- **Change the draft itself.** Simple, but then we cannot see any more what the model wrote, and the check of the hash means nothing.
- **Save every change as a new version of the draft.** Needed when several people work on one reply. Now one person changes and approves in one step.
- **Check the new text like an answer of the model.** The reviewer may know things that are not in the knowledge base. A person is responsible for what they write.

## Consequences

A reviewer can write a promise, and we do not stop that. We can see who did.

Text that is changed but not approved is lost when the page closes.

The hash only covers what the workflow made. Someone who owns the database and switches the rules off could change the text of the reviewer without a trace.

Changes also show where the workflow is not good enough yet. Nothing uses that now: only a rejection can become an eval case.
