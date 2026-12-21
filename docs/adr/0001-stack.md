# 0001. Python backend and Nuxt dashboard in one repository

- Status: Accepted
- Date: 2026-12-21

## Context

The platform needs LLM calls, document parsing and evals, plus a review interface with login. One person builds it.

## Decision

Python 3.12 with FastAPI and Pydantic for the backend. Nuxt 4 with strict TypeScript for the dashboard. Both live in one repository.

## Alternatives

- **TypeScript everywhere.** One language, but Python is stronger for evals and document work.
- **Python with server-rendered HTML.** Simpler to run, but the review page needs interaction, such as highlighting the source of a claim.
- **Two repositories.** A change to the API and the dashboard would need two pull requests.

## Consequences

One pull request can change both sides. We maintain two toolchains, and the types on both sides of the API can drift apart. Generating the TypeScript types from the OpenAPI schema is an option once there are real endpoints.
