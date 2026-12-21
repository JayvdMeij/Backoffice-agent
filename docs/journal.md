# Journal

What really went wrong or turned out differently while building, with evidence. Newest entry last. Only real events: no invented problems or numbers. Lessons that matter move to [learnings.md](learnings.md).

## 2026-12-21: TED does not contain the tender documents

- **Expected:** summarise requirements from "the document" and point to the place in it.
- **Found:** TED returns the notice only. `document-url-lot` links to external portals, such as `publicprocurement.be` and `evergabe-online.de`.
- **Decision:** use the notice as the only source and say when something may only be in the tender documents. Opening those links would break our own rule about URLs in untrusted content.

## 2026-12-21: A deadline that looked missing was in the XML

- **Expected:** notice 886473-2026 would be a real example of a missing deadline, because `deadline-receipt-tender-date-lot` was absent from the search result.
- **Found:** the XML has 2027-01-04 in `ParticipationRequestReceptionPeriod`, and the correction text mentions the same date.
- **Consequence:** the example was wrong and was changed before it became an eval case. The parser must read the XML, not trust the search fields.

## 2026-12-21: A contract value of 0 means "not given"

- **Found:** the same notice has `FrameworkMaximumAmount` set to `0`. Our value rule would have read that as below €50,000 and proposed `no_go` for the wrong reason.
- **Fix:** `zero_means_missing` in the company profile. The code that applies it comes in phase 2.

## 2026-12-21: Personal data in free text

- **Expected:** removing the contact fields would be enough to clean a notice.
- **Found:** the correction text of the same notice is signed with a person's name.
- **Consequence:** fixtures need redaction on free text and a manual check before they are committed.

## 2026-12-21: The newest tools did not fit together

- **Found:** Nuxt 4.7.1 requires Node `^22.22.3 || ^24.15.0 || >=26.0.0`, so the locally installed Node 25.2.1 is not supported. `typescript-eslint` accepts TypeScript `<6.1.0`, while the newest version is 7.1.2. The FastAPI test client warned that `httpx` is deprecated in favour of `httpx2`.
- **Fix:** Node 24 in `.nvmrc`, `engines`, Docker and CI. TypeScript stays on 6.0. The backend tests use `httpx2` and fail on warnings.

## 2026-12-21: The command line left database connections open

- **Found:** `test_a_failed_run_leaves_no_draft` failed with `Exception ignored in: <function BaseConnection.__del__>`. `draftline run` opened a connection pool and never closed it.
- **Why we saw it:** the tests treat warnings as errors. With default settings this would have been a line nobody reads.
- **Fix:** `connect` is now a context manager that always closes the pool.

## 2026-12-21: A missing API key is not an API error

- **Expected:** every problem with the Claude API is an `AnthropicError`.
- **Found:** without credentials the SDK raises a plain `TypeError` ("Could not resolve authentication method"), so our error handling missed it and the command would have shown a stack trace.
- **Fix:** the live backend turns it into a message that says which variable to set, with a test.
