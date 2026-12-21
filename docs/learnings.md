# Learnings

The most important lessons from the [journal](journal.md): what went wrong, why, how it was fixed, and which test or eval case guards it now. Only problems that are in the journal.

A lesson is added once its fix is guarded by a test or an eval case.

## Look at real data before paying for a model

- What happened: two decision rules were wrong about real notices. Many normal Dutch tenders would have gone to a person, and a value of 1 euro would have meant a rejection.
- Cause: the rules were written from the documentation and one example.
- Fix: list what the rules say about 81 real tenders first, which is free.
- Guarded by: `test_places` and `test_a_placeholder_is_not_a_value`.

## Treat warnings as errors

- What happened: the command line never closed its database connections.
- Cause: the pool was opened in one place and nobody owned closing it.
- Fix: `connect` is a context manager.
- Guarded by: every test, because a warning fails the run. `test_a_failed_run_leaves_no_draft` found it.

<!--
## Title
- What happened:
- Cause:
- Fix:
- Guarded by:
-->
