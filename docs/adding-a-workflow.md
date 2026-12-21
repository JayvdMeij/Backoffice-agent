# Adding a workflow

For colleagues without a technical background: how to suggest a piece of recurring work, and how it becomes a workflow. The second half is for the developer who builds it.

## Is it a good fit?

- It comes back often and roughly follows the same steps.
- The input is text, such as an email, a document or a notice.
- A colleague can judge quickly whether the draft is right.
- A wrong draft does no harm as long as someone checks it first.

## What to prepare

1. **The work.** What comes in, what you do with it and what comes out.
2. **Examples.** Around ten, including difficult ones, with the right outcome and why. Remove names and other personal data.
3. **The rules.** When is the answer clearly yes, clearly no, and when should a person decide?
4. **What must never happen.** For example, promising a price.

Your examples become the tests that show whether the workflow is good enough. Later you add more from the dashboard: reject a draft, say what it should have been, and it becomes a test.

## For the developer

Copy `backend/src/draftline/workflows/example/` to a new folder. The folder name is the name of the workflow. The core finds it by itself; you should not need to change anything in `core/`. If you do, write in the [journal](journal.md) why.

| File | What goes in it |
|---|---|
| `schemas.py` | The input, and the draft. Unknown facts are null, never a guess. |
| `prompts/<agent>.v1.md` | The instructions. A new version is a new file. |
| `workflow.py` | The steps, the source text, the view for the reviewer, the action after approval, and what to ask when a rejection becomes an eval case. |
| `__init__.py` | Defines `workflow`. |

Then add the examples from the colleague as cases in `evals/<workflow>/cases/`, with the right answer and why. Use at least one case for each category, including a hidden instruction in the text.

Keep in mind:

- Pass text from outside as `UntrustedData`. Never put it in the prompt file or the instructions yourself.
- `run` only prepares. Everything that changes something outside the system belongs in `execute`.
- Use `ctx.as_of` for today's date.
- `execute` runs once per draft, even when it fails. A person decides what happens next.

Measure and save the answers for mock mode. This costs money, so set a limit:

```bash
uv run --env-file ../.env draftline eval <workflow> --mode live --record --budget-usd 0.50
uv run draftline eval <workflow>
```

Save a good result as `evals/<workflow>/baseline.json` and add the workflow to the eval step in `.github/workflows/ci.yml`.
