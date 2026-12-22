# 0016. Ask HubSpot what happened to a deal, instead of waiting for a message

- Status: Accepted
- Date: 2026-12-22

## Context

We want to know what becomes of an approved lead. HubSpot can call us when a deal changes (webhook), or we can ask (polling).

## Decision

`draftline follow-up <workflow>` asks for the stage of every deal we made. Only a change is saved, and the draft shows the list. A deal that was removed is a state too.

This is an optional part of the workflow interface. Workflows whose results do not live on somewhere else do not have it.

## Alternatives

- **A webhook.** Faster and fewer requests, but it needs a public address and a check of the signature. Draftline runs locally, and the service keys of HubSpot cannot be used for webhooks.
- **Ask when someone opens the draft.** Always up to date, but then reading a page depends on HubSpot, and nobody sees when something changed.

## Consequences

We see a change only when the command runs, and miss a stage that lasted shorter than that. It asks for one deal at a time, which is fine for hundreds and not for many thousands.

This changed the core: a table, a command and a field in the API. See the [journal](../journal.md).
