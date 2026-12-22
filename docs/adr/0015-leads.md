# 0015. Who the lead is, and how it gets into HubSpot

- Status: Accepted
- Date: 2026-12-22

## Context

An awarded contract has an owner, such as a water authority, and a contractor. Either can be a customer, and the contractor can also be a competitor. The CRM belongs to colleagues who change things in it.

## Decision

**One signal, one draft, one deal.** A signal is one lot of an award, because every lot has its own winner. The agent answers what the text says about pumps, about their role in the contract and about maintenance. Code then decides, as in [ADR 0009](0009-code-decides.md):

| Situation | Proposal |
|---|---|
| Pumps are a part of a larger job | lead: the contractor, who has to buy them |
| The text says that maintenance is still open | lead: the owner |
| The contractor makes, sells or maintains pumps | no lead |
| No pumps, or pumps we do not supply | no lead |
| Unclear, a quote that does not exist, or several winners | a person has to look |

- **The register beats the model.** Contractor, owner and country come from the fields of the notice. In news they come from the text, and a name only counts when it is literally there.
- **Known pump makers are a list in code.** A notice does not say that the winner is a competitor, so the model would have to guess from memory.
- **No amount in the deal.** The value of the contract is not what we could earn.
- **Look first, then create. Never change.** Two custom properties with a unique value recognise the company and the signal. A company that a colleague added by hand is found by name. Several with the same name: nothing is written, and the draft says so.
- **The destination is part of the draft.** Without a key, a lead becomes a file. The reviewer approves what the screen says, also when someone adds a key in between.

## Alternatives

- **Create or update in one call (upsert).** One request less, but it would overwrite the name or the stage that a colleague changed.
- **Trust the registration number on TED.** Buyers type anything there, also phone numbers. We check the form, and the check digit for Belgium and Germany.
- **Write to HubSpot with a tool of the agent.** Then a text from outside could try to use it.

## Consequences

A company with another name and no valid number is created twice. A person has to merge those.

When HubSpot fails after the company was made, the company stays without a deal. The approval is final, so someone has to run the signal again. That finds the company and only adds the deal.

A lead with several winners is never created automatically, also when all of them could be customers.
