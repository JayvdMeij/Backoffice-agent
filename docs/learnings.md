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

## A list is a better question than a verdict

- What happened: the agent answered "unclear" when a notice named no certificate, and counted papers of staff as papers of the company.
- Cause: we asked for one verdict, so silence, staff and company ended up in the same answer.
- Fix: the agent lists the demanded papers with their holder. Code decides what counts, and an empty list means none.
- Guarded by: `test_credentials`, `herzebrock-maintenance` and `defence-sites-maintenance`.

## Never ignore a fact because it is in the wrong place

- What happened: a tender of EUR 4.3 million got `go`, because the amount was only in the text.
- Cause: the design read the value from the fixed field and nowhere else.
- Fix: the agent reports the amount with a quote, and code checks that the amount is in it.
- Guarded by: `test_a_value_in_the_text_is_checked_and_shown_with_its_source` and `nissewaard-value-in-text-too-large`.

## A good score can hide what the cases do not contain

- What happened: the first baseline had no wrong `go`. The same version made two on new cases.
- Cause: no case looked like those tenders.
- Fix: add cases of kinds that are missing, and measure the old version on them too.
- Guarded by: `bad-homburg-reference-amount`, which can still go wrong in a repeat.

## Check what a text is, not what it looks like

- What happened: a copy of our closing marker with an invisible character in it was not recognised.
- Cause: the filter compared characters, while a model can read the text as if the invisible one is not there.
- Fix: remove invisible characters first, then look for the marker.
- Guarded by: `test_text_cannot_close_or_open_a_data_block` and `injection-invisible-characters`.

## A safety rule only works if everything goes through it

- What happened: calls to the model skipped our host check, and logs skipped our redaction.
- Cause: both rules were built for one place, and the other places were never listed.
- Fix: one module opens connections, and one filter handles all logs.
- Guarded by: `test_only_one_module_opens_connections` and `test_logs.py`.

## A saved copy must read exactly like the original

- What happened: our commit hook changed saved notices a little, so mock mode would not find the answer to a new eval case in CI.
- Cause: the exact text is part of the question, and nobody compared the copy with the original after a commit.
- Fix: trim the text while reading, so both give the same question.
- Guarded by: `test_the_copy_survives_a_hook_that_trims_lines`.

## Test what the program sets up, not what the test sets up

- What happened: errors of the API were logged with email addresses in them, while the tests for redaction passed.
- Cause: the tests added a log handler themselves. The API had none.
- Fix: the API sets up its own handler, and the test starts the real module in a separate process.
- Guarded by: `test_the_api_redacts_its_own_logs`.

## Something that runs every day must know what it did yesterday

- What happened: the scheduled job would have made and paid for the same drafts every day.
- Cause: looking back 30 days was fine for a command that a person starts.
- Fix: every run saves a hash of its input, and limits are counted over all runs.
- Guarded by: `test_the_same_input_is_done_once` and `test_the_limit_of_the_month_counts_earlier_days`.

## Check what a field really holds before you trust it

- What happened: the field for the registration number of a company also held phone numbers and codes that someone made up.
- Cause: we read the name of the field, not a hundred real values.
- Fix: only a number with a valid form and check digit counts.
- Guarded by: `test_only_a_valid_number_counts`.

## Give the model an answer for every situation

- What happened: a builder was proposed as a lead for a pumping station that was already finished.
- Cause: the agent could only choose between "part of a larger job" and "the contract itself". Neither fits work that is done.
- Fix: a new answer, `already_installed`.
- Guarded by: the eval case `news-maintenance-open`.

## Read what comes out, also when the evals pass

- What happened: replies to customers left out what we did not know, without saying so.
- Cause: the eval cases checked the decision and not the text. The prompt even told the agent to leave it out.
- Fix: a separate item for every part that the knowledge base does not answer.
- Guarded by: the eval case `half-known-question`.

## Look before you change something that others use

- What happened: when the same lead came back, our plan would have put the deal in HubSpot back to its first stage and changed its name.
- Cause: we planned one call that creates or updates, and thought of the record as ours.
- Fix: look first, and never change what exists.
- Guarded by: `test_the_same_signal_twice_makes_one_deal` and `test_a_company_that_a_colleague_added_is_used_and_not_changed`.

## Use what the company wrote down before what the model thinks

- What happened: a question from a customer went to the wrong team.
- Cause: the articles in the knowledge base name the team, but our code took the guess of the model.
- Fix: the article decides.
- Guarded by: `test_the_article_decides_the_team_and_what_is_left_to_do`.

## Clean a text before you change its form

- What happened: a phone number at the start of a line could pass the filter for Claude. We found it by reading our own code.
- Cause: the draft became JSON first. A line break is then written as `\n`, so the letter `n` stood right before the number. The filter skips a number that follows a letter.
- Fix: clean every text first, then make the JSON.
- Guarded by: `test_text_from_outside_is_cleaned_and_cannot_leave_its_block`.

<!--
## Title
- What happened:
- Cause:
- Fix:
- Guarded by:
-->
