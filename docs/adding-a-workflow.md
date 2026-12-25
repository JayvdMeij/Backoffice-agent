# Adding a workflow

How a piece of recurring work becomes a workflow in Draftline. The first part is for the colleague who does the work now, and needs no technical knowledge. The second part is for the developer who builds it.

## What a workflow does

Something comes in, such as an email. Draftline reads it and prepares a **draft**: a proposal with the reasons and the sentences it is based on. You read the draft and approve or reject it. Nothing happens before you approve.

So a workflow takes over reading, looking things up and writing a first version. It does not take over the decision.

## Is it a good fit?

- It comes back often and roughly follows the same steps.
- What comes in is text, such as an email, a document or a notice.
- You can judge quickly whether the draft is right. If checking takes as long as doing it yourself, it saves nothing.
- A wrong draft does no harm as long as someone checks it first.

If one of these is a no, talk about it first. Maybe a part of the work does fit.

## What to prepare

1. **The work.** What comes in, what you do with it and what comes out.
2. **Examples.** Around ten, including difficult ones, with the right outcome and why. Remove names and other personal data.
3. **The rules.** When is the answer clearly yes, clearly no, and when should a person decide?
4. **What must never happen.** For example, promising a price.

A page of text is enough. The difficult examples are worth the most: they show where your work needs thinking.

## An example

This workflow does not exist. It shows what a good proposal looks like.

> **The work.** Suppliers email us an order confirmation. I compare it with our order: products, numbers, price and delivery date. If everything matches I file it. If not, I write to the supplier.
>
> **Examples.** Ten confirmations. Six match. In one the date is a week later, in one the price is higher, in one a product was replaced by another type, and one has no order number.
>
> **The rules.** Everything the same: fine. Another price or product: always a question to the supplier. Up to two days later: fine, but tell me. No order number: I decide.
>
> **What must never happen.** Accepting a higher price, or sending something to the supplier that I have not read.

What Draftline would make of it: a draft that says "matches" or "does not match", with the differences and the sentence from the confirmation. When something differs, it also has a proposed email to the supplier. Without an order number it says so and does not guess which order is meant.

## Who does what

| Step | You | The developer |
|---|---|---|
| 1. Propose | Write down the four points above | Asks questions, and says whether it can be built |
| 2. Agree | Check the right answer of every example | Turns the examples into tests |
| 3. Build | Answer questions about exceptions | Builds it and measures how many examples go right |
| 4. Try | Read real drafts, and reject the wrong ones with a reason | Fixes mistakes and measures again |
| 5. Use | Keep reading every draft before you approve | Keeps an eye on errors and costs |

## When is it good enough?

You decide that together before building, not afterwards. Ask these questions:

- **Which mistake is dangerous?** Accepting a higher price is worse than asking a question too many. A dangerous mistake counts more than a good average.
- **Does it say so when it does not know?** A draft that asks is better than one that guesses.
- **Does it also work on examples it was not built on?** The developer keeps some apart for this.
- **Does checking a draft take less time than doing the work?** If not, stop or change it.

It will never be always right. That is why a person keeps approving.

## When a draft is wrong

Reject it and write what is wrong, what it should have been, and where you see that. In the dashboard your rejection can become a test, which fails until the mistake is fixed. The same mistake is then noticed when it comes back.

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
