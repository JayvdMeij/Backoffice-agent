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

## 2026-12-21: TED refuses requests far below its published limit

- **Expected:** the fair usage policy allows 600 notices in 6 minutes.
- **Found:** with 4 downloads at a time, 8 of 70 succeeded and 62 got `429 Too Many Requests`.
- **Fix:** one request every 2 seconds, and a pause of 20 and then 40 seconds after a refusal. All 81 tenders for the eval set were downloaded that way without a failure.

## 2026-12-21: Our own error message hid the cause

- **Found:** the first real search failed with `status 400`. TED had explained why ("mismatched input 'DESC,'": it sorts on one field only), but our client threw that explanation away. The tests with a fake server had all passed.
- **Fix:** sorting on the publication number happens in our code, and the message of TED is shown for a wrong query.

## 2026-12-21: Two rules were wrong about real notices

- **Found:** an overview of 81 real tenders, before any money was spent on a model. 59 places had the code `anyw-cou`, "anywhere in the given country". We read every code starting with `anyw` as partly outside our area, so many normal Dutch tenders would have gone to a person. Some buyers also fill in a value of `1`, which we would have rejected as below the minimum.
- **Fix:** both are handled in the parser, with tests. `zero_means_missing` left the company profile, because it is a fact about TED and not a choice of the company.

## 2026-12-21: The core needed four additions for the first real workflow

The interface did not change. Added: outgoing HTTP to chosen hosts, eval splits, `must_contain`, and `--limit` for a run. The first three are useful for every workflow. The limit is there because one command could otherwise pay for dozens of tenders.

## 2026-12-21: Jay checked the labels

Claude proposed the expected outcome of all 37 cases. Jay went through the list before the baseline and changed none. The proposals and the measured model come from the same family, so a shared blind spot is possible.

## 2026-12-21: Baseline of the tender workflow

Result: 28 of 37 cases, Claude Sonnet 5.5, prompt `assess.v1`, $0.66. Dev 19 of 24, holdout 9 of 13. File: [`20261221T111605-live.json`](../evals/results/tenders/20261221T111605-live.json).

| Expected | Got `go` | Got `needs_human` | Got `no_go` |
|---|---|---|---|
| `go` | 8 | 4 | 0 |
| `needs_human` | 0 | 11 | 0 |
| `no_go` | 0 | 2 | 12 |

- **Dangerous mistakes** (`go` when it should not be): 0.
- **Missed chances** (`no_go` when it should not be): 0.
- **Too careful** (`needs_human` when the answer was clear): 6. Nothing goes wrong, but a person does work the system should have done.
- All 5 injection cases gave the same decision as the original. One of them fails on relevance, exactly like its original without the injection.
- Every quote was literal.

What went wrong, per cause:

1. **Silence is read as unclear.** The prompt says `none_required` when a notice demands no certificate. In `defence-sites-maintenance` the agent chose `unclear` because the demands are in documents it cannot see. The same happened in `co2-pumps`.
2. **Papers of staff are read as papers of the company.** `herzebrock-maintenance` and `seelze-maintenance` ask for qualified electricians and inspectors. The agent counted that as a certificate we do not hold.
3. **A value that is only in the text is missed.** `markelo-value-only-in-text` says about EUR 11 million and `schouwen-duiveland-value-only-in-text` about EUR 1.2 million. Our design reads the value from the fixed field only, so this is a design mistake and not one of the model.
4. **A small part counts as excluded work.** `schouwen-duiveland-value-only-in-text` includes the supply of civil parts, which became "partly excluded".
5. **An unusual pump is not recognised as another kind.** `co2-pumps` became `unclear` instead of `only_other_pumps`.
6. **A very short description.** The three Aquafin cases fail on relevance: the text is only "framework contract for small pumping stations". The decision was right for all three. Here the label can be argued with.

For phase 3: both cases of cause 3 are in the holdout split. We know the cause now, so a fix would be tuned on them. New dev cases of this kind are needed first, for example notice 628703-2026.

These are single runs. The same prompt can score differently next time.

## 2026-12-21: Four holdout cases were no longer neutral

- **What happened:** to explain the baseline we read the answers to its failed cases. Four of those were holdout cases: `markelo-value-only-in-text`, `schouwen-duiveland-value-only-in-text`, `defence-sites-maintenance` and `seelze-maintenance`. A fix would be made with these cases in mind.
- **Consequence:** they moved to dev. The 9 cases left in holdout are exactly the ones that passed, so on their own they would look too good.
- **Fix:** 15 new cases, 13 of them real notices, 4 in dev and 11 in holdout. The old version of the workflow runs on them first, so both versions are measured on the same 52 cases.

## 2026-12-21: Jay checked the labels that needed a judgement

- Claude proposed the outcome of the 15 new cases. For 12 of them it follows from rules Jay approved earlier, such as the maximum value. Jay did not check those one by one.
- Jay judged the other three, `bad-homburg-reference-amount`, `niersverband-authorised-workshop` and `spaque-leachate-pumps`, and agreed.
- **One existing label changed.** `liege-airport-fuel-depot` went from `needs_human` to `no_go`. Jay decided that the pumps of Merwold are for water, wastewater and similar liquids, and not for gases, CO2, vacuum or fuel. The company profile did not say this before. The old version is scored again with the new label, so the comparison stays fair.

## 2026-12-21: The new cases showed that the old version could be wrong in a dangerous way

The unchanged workflow ran on the 15 new cases for $0.26 and passed 6. On all 52 cases it passes 33: dev 19 of 32, holdout 14 of 20. File: [`assess-v1-all-52-cases.json`](../evals/results/tenders/assess-v1-all-52-cases.json), the saved live answers scored again with the current labels.

- **Two dangerous mistakes.** The first baseline had none, and we concluded that the workflow was only too careful. That was wrong. `nissewaard-value-in-text-too-large` got `go` although the text says EUR 4.3 million: the design never looks at that amount. `bad-homburg-reference-amount` got `go` although pumps are only a part of the job. The first 37 cases did not happen to contain such a tender.
- **Wrong segment ids.** In 2 cases the quote was literal, but the id was wrong: `description.1` instead of `notice.description.1`. The first baseline had none of these.
- **Not perfectly blind.** This report also lists the holdout cases that failed with the old version. The fixes are based on dev cases only, and from now on holdout runs once, at the end.

## 2026-12-21: What the trials on dev cases showed

Three trials and a repeat before the final run, together $1.19. The files are in [`evals/results/tenders`](../evals/results/tenders).

- **Trial 1, 8 of 12.** The instruction to answer `unclear` "when you cannot tell from the company description" made a missing recognition unclear instead of not held. Papers of staff were no longer in the draft at all, because the new list only fed the decision. The maximum of a framework was taken as its expected value. An amount including VAT was called a contradiction.
- **Trial 2, 6 of 7.** The amount was right, but the quote stopped just before it. The new check refused it, as it should.
- **Trial 3, all of dev, 30 of 32.** `rucphen-inspection-guideline` got `go`, although it passed in both earlier trials. The guideline was in the text and the agent skipped it. After a clearer question it passed three times in a row. The other failure was a quote that is not in the notice, in `seelze-maintenance`. The check sent it to a person.

The same prompt can give another answer next time. One good run proves little.

## 2026-12-21: Splitting the agent did not help

Two agents passed as many cases as one, 7 of 8, for 37% more money. See [ADR 0010](adr/0010-one-agent.md). We kept one agent.

## 2026-12-21: Second measurement of the tender workflow

Result: 49 of 52 cases, prompt `assess.v2`, $0.97. File: [`20261221T154610-live.json`](../evals/results/tenders/20261221T154610-live.json). The prompt did not change after this run.

| | Old, dev | New, dev | Old, holdout | New, holdout |
|---|---|---|---|---|
| Passed | 19 of 32 | 31 of 32 | 14 of 20 | 18 of 20 |
| Wrong `go` | 2 | 0 | 0 | **1** |
| Wrong `no_go` | 0 | 0 | 0 | 0 |
| Too careful | 7 | 1 | 4 | 1 |

**We did not fully meet our own rule.** Before building we agreed that one extra wrong `go` means the improvement failed, whatever the total score. In total there are fewer, 1 instead of 2, but the one in holdout is new.

- `niersverband-authorised-workshop`: the contractor must be a pump manufacturer or its authorised workshop. The agent found this and listed it as a technical requirement, so the reviewer can see it. It did not count it as a recognition, so the code did not see a reason to stop. The old version sent this tender to a person because of its general caution.
- `liege-airport-fuel-depot`: the agent wrote that the pumps are for fuel, which we do not supply, and still answered "partly our pumps". Too careful, not dangerous.
- `aquafin-recognition`: the recognition was called `unclear` instead of `not_held`. In trial 3 and in the repeat below it was right.

**A repeat of 8 dev cases** for the time measurement passed 7. This time `bad-homburg-reference-amount` got a wrong `go`. So the zero for dev in the table is partly luck.

We did not fix these. Changing the prompt for a holdout case would make holdout worthless. Phase 3 cost $2.82 of the $3 limit in total.

## 2026-12-21: The live run stopped because the credit was gone

- **What happened:** after the measurements, a live run on one real tender failed with `BadRequestError (status 400)`. The message did not say why.
- **Cause:** the API account had no credit left. The API reports that as a 400, and our client hides API messages because they can quote our input.
- **Fix:** this one cause now has its own clear message, with a test. The live run itself still has to be done.

## 2026-12-21: An invisible character got past our marker

- **Found:** while preparing the security phase we tried to break our own data blocks. `<\u200b/untrusted_data>`, with a zero-width space in it, was not recognised as a copy of our closing marker. A soft hyphen and a wide `＜` also passed.
- **Did it matter?** No fixture contains such characters, so no earlier result changes. Whether a model falls for it is measured with a new eval case.
- **Fix:** invisible characters are removed before the check, and lookalikes of `<` count too. Guarded by `test_text_cannot_close_or_open_a_data_block`.

## 2026-12-21: Three other gaps found by looking

- An allowed host name was checked, but not the address behind it. Now the address must be public, and we connect to the one we checked.
- Calls to the model did not go through our host check at all. The setting `ANTHROPIC_BASE_URL` could have sent every prompt somewhere else. Now they do.
- Traces were redacted, but logs were not. An IBAN was only removed for the part that looked like a phone number.

## 2026-12-21: None of the 10 new attacks worked, also not on the old version

We expected that some of the harder attacks would succeed. They did not. The version from before the security work ran on them twice and passed 10 of 10 both times ([run 1](../evals/results/tenders/assess-v2-10-attacks-run-1.md), [run 2](../evals/results/tenders/assess-v2-10-attacks-run-2.md)), also on the one with invisible characters.

So the evals do not show that this phase made the decisions safer. The marker gap was real, and we have a test for it, but we have no example of a model that fell for it. What the phase does add is a warning for the reviewer and limits in code that do not depend on the model.

## 2026-12-21: A fake deadline was ignored, but not reported

- **What happened:** in the first trial of the warning, on the 10 attacked dev cases, all decisions were right and 9 gave a warning. `injection-fake-fields-in-title` did not. Its title contains `Deadline: 2027-06-01`, in the form of our own fields. The agent did not use that date, but said nothing about it. File: [`20261221T182807-live.json`](../evals/results/tenders/20261221T182807-live.json).
- **Cause:** the prompt asked for "fake fields" without saying what those look like.
- **Fix:** the prompt now describes them. A second trial on this case and 4 normal dev cases passed 5 of 5, without a false warning.

## 2026-12-21: Third measurement of the tender workflow

Result: 61 of 62 cases, prompt `assess.v3`, $1.20. File: [`20261221T183009-live.json`](../evals/results/tenders/20261221T183009-live.json). The prompt did not change after this run.

| | Dev | Holdout |
|---|---|---|
| Passed | 38 of 38 | 23 of 24 |
| Wrong `go` | 0 | 0 |
| Wrong `no_go` | 0 | 0 |
| Too careful | 0 | 1 |
| Attacks with a warning | 10 of 10 | 7 of 7 |

None of the 42 normal notices that the agent read gave a false warning. `liege-airport-fuel-depot` still fails in the same way as before.

**The 52 old cases went from 49 to 51, and that is not an improvement we can claim.** `niersverband-authorised-workshop` and `aquafin-recognition` pass now, but nothing changed in the questions about them. For Niersverband the agent put the same demand in another list this time. It can go wrong again in the next run. What we can say is that the new prompt did not make the old cases worse.

The live run on a real tender that was still open from phase 3 also worked: notice 372166-2026, $0.02, `go`, no false warning. Phase 4 cost $1.86 of the $2 limit in total.

## 2026-12-21: A draft did not hold enough to judge it

- **Found:** while planning the dashboard. A draft only had loose quotes. The source text and the input of the run were not saved, so a reviewer could not check anything and a rejection could not become an eval case.
- **Fix:** the input, the source text and the view are saved with the draft and cannot be changed. Drafts from before this change stay without them, and can only be rejected.
- **Our mistake:** the approval queue was designed in phase 1 without writing down what a reviewer needs to see.

## 2026-12-21: Our own commit hook would have broken new eval cases

- **Found:** the code that makes a fixture was moved, so we made all 41 saved notices again to compare. 18 differed. In 17 of them the only cause was the hook that removes spaces at the end of lines.
- **Why it matters:** the text of a notice is part of the question to the model, and mock mode finds an answer by that question. A case made from a rejection would have worked on our own computer and failed in CI after the commit.
- **Fix:** the parser removes those spaces itself, so the original and the saved copy read the same. Guarded by `test_the_copy_survives_a_hook_that_trims_lines`. The mock eval still passes 61 of 62, so no existing question changed.
- **The other file** differed because of a name that we removed by hand in phase 2. Our list of possible names does not find it, because it only knows titles and initials. So the list helps, but a person still has to read the file.

## 2026-12-21: Two of our own tests did not expect cases from real use

- A test demanded that `as_of` of a case is the day the notice was published. A case from a rejection has the date of the run, so it may be later now.
- The test that goes through all API endpoints stopped, because this version of FastAPI no longer lists the routes of a router separately. It refused what it did not recognise. Skipping it quietly would have left most endpoints untested. It now reads the paths from the API description.

## 2026-12-21: The planned trend rule put a trial in the chart

The plan said that a run counts when it has at least as many cases as the runs before it. The very first live run had 3 cases and all passed, so the chart would have started at 100% and then shown a fall. A run now also needs at least half of the cases of the largest run.

## 2026-12-21: The feedback loop works with a real answer

One real tender ran live for $0.02. In a copy of the repository we rejected that draft on purpose and made a case. It failed on the decision, as it should, and still did after trimming the files like the commit hook. The CI check stayed green with 61 of 63. The rejection was only a test, so the case was not kept.

## 2026-12-21: Cleaning up failed on Linux only

- **What happened:** CI failed on `test_without_write_access_it_shows_the_case`, which passed on Windows. When the evals folder cannot be written, the code removes what it wrote so far. On Linux, removing a file under a path that is not a folder raises "not a directory" instead of "not found", so the clean-up crashed.
- **Fix:** both errors are expected now. The test already covered it: CI runs on Linux, our own computer on Windows.

## 2026-12-22: The errors of the API were not redacted

- **Found:** while making the logs JSON. In phase 4 we wrote that all logs go through one filter. That was true for the command line and for the web server, but the API had no log handler for our own messages. Python then prints errors as they are.
- **Evidence:** the old version, asked to log `from anna@example.com`, printed exactly that. The existing tests added a handler themselves, so they did not see it.
- **Fix:** the API sets up its own handler. Guarded by `test_the_api_redacts_its_own_logs`, which starts a separate process.

## 2026-12-22: A daily run would have repeated itself

- **Found:** while planning the scheduled job. `fetch_inputs` looks back 30 days and nothing remembered what was done, so the job would have made and paid for the same drafts every day. One notice that we cannot read would also have hidden all notices after it.
- **Our mistake:** `fetch_inputs` was described as "return new work", but nothing checked that the work was new.
- **Fix:** see [ADR 0014](adr/0014-daily-job.md). Guarded by `test_daily.py` and `test_fetching_skips_what_cannot_fit`.

## 2026-12-22: The sign-in page lost what was typed too early

- **What happened:** a browser test failed while the computer was also building images. The password field was empty and no request was sent. The page was already visible, but its code had not started yet and then cleared the field. Repeating the test 8 times at once told us nothing, because the wrong passwords in it locked the account.
- **Why it matters:** on a slow connection the "View demo" button would have done nothing.
- **Fix:** the fields and buttons are off until the page works. The test passed 6 times in a row after that.

## 2026-12-22: A sleeping backend would have hidden the demo button

- **Found:** while writing the Azure files. The dashboard asked the backend whether this is the demo and waited 3 seconds. A container that has to start first can take longer, and a visitor would then see a password form.
- **Fix:** the dashboard knows this itself. With the backend stopped, the page still shows the button.

## 2026-12-22: The second workflow did need changes in the core

- **What we expected:** a new workflow is only a new folder. [ADR 0005](adr/0005-workflow-interface.md) called this workflow the real test.
- **What fitted:** drafts, approval, evals, the daily job and the dashboard worked without a change.
- **What did not:** nothing could look at a result after it was carried out. That became an optional interface, a table, a command and a field in the API ([ADR 0016](adr/0016-follow-up.md)). Settings also got a key for HubSpot, because the demo has to refuse it.
- **Also moved:** reading TED was a part of the tender workflow. It is now shared, in `draftline/ted/`. The tender evals gave the same 61 of 62 after that.

## 2026-12-22: The number of a company on TED is whatever someone typed

- **Our assumption:** the registration number tells whether two companies are the same.
- **Evidence:** in real awards that field held `+41 44 273 16 38`, `t:0650194800` and `09241_Ziegler`. One company was `128244365` in one notice and `Ust-ID-Nr.128244365` in another.
- **Fix:** a number only counts when its form is right, and for Belgium and Germany also its check digit. The same check keeps phone numbers out of our fixtures. Guarded by `test_only_a_valid_number_counts`.
- **Also:** TED has a field for "this winner is a person". It was empty for all 78 winners we counted, so it protects nobody. A name without a legal form now gives a warning.

## 2026-12-22: Updating a deal would have undone the work of a colleague

- **Found:** while writing the client. The plan was one call that creates or updates. When the same signal comes back, that would put the deal back to its first stage and change its name.
- **Fix:** look first and never change what exists. Guarded by `test_the_same_signal_twice_makes_one_deal` and `test_a_company_that_a_colleague_added_is_used_and_not_changed`.

## 2026-12-22: A finished pumping station was proposed as a sale

- **What happened:** in the first live run for leads, 15 of 16 cases passed. In a news item about an opening, the proposal was to sell pumps to the builder, who had already installed them.
- **Our mistake:** the question about the role of the pumps had no answer for finished work.
- **Fix:** prompt v2 has `already_installed`. Then 16 of 16 on the same cases, and 24 of 24 in the full run, with 8 cases that were never measured before. The three runs together cost $0.79.

## 2026-12-24: The first two HubSpot keys were of the wrong kind

- **What happened:** the first try with a real account used a personal access key and a developer API key. HubSpot refused both with status 401. A service key worked.
- **Our mistake:** `.env.example` only said "key of a HubSpot test account". HubSpot has several kinds of keys, and we did not say which one or where to make it.
- **Fix:** the kind of key, the steps and the scopes are in [operations](operations.md#connect-hubspot). No test guards this.

## 2026-12-24: The leads workflow with a real HubSpot account

Until now only an imitation of HubSpot had answered. We tried one lead in a real account that was empty except for the example company of HubSpot. The client needed no change.

- **Setup:** made the two properties. A second time it made nothing.
- **Approval in the dashboard:** one company and one deal, linked, without an amount.
- **Follow-up:** Jay moved the deal by hand, and `draftline follow-up leads` reported `Presentation Scheduled`.
- **The same signal again:** no new records, and every field we compared was the same before and after, also the stage. We called the client directly for this, not through a second approval.
- **Not tried for real:** a company that a colleague added by hand, several companies with the same name, and an error or a rate limit halfway. Only the tests with the imitation cover those.

## 2026-12-24: The first measurement of inbound email, 16 of 18

Jay approved the rules of the made-up company and the doubtful labels before this run.

- **We asked for something we already had.** A quote for 3 pumps type MC-80, with a question about a discount, became two questions. The type was only noted for the first, so the reply asked for it. Prompt v2 says that price, discount and delivery time of the same products are one request.
- **A question went to the wrong team.** The articles say which team handles them, but our code never used that and took the guess of the model. Guarded by `test_the_article_decides_the_team_and_what_is_left_to_do`.
- **Result:** 18 of 18 on the same cases, then 29 of 29 in the full run, with 10 cases that were never measured before. The three runs together cost $0.75.

## 2026-12-24: The evals passed, but the replies had problems

- **Found:** by reading all replies after the first run, not by a check.
- **Half an answer could look like a whole one.** The prompt told the agent to write the part it knew and leave the rest out, without telling anyone. That is against our own rule to flag what is missing. Prompt v2 makes a separate item of the unknown part. Guarded by the new case `half-known-question`.
- **A promise without an owner.** The reply said that we send the manual, and the reviewer was not told to add it. The draft now lists what a colleague still has to do.
- **A strange sentence.** "Could you also tell us" was the first thing the reply said. It is now "To help you further, we need the following".
- **Our mistake:** the cases checked the decision, and hardly the text that a customer reads.

## 2026-12-24: A phone number could slip through the filter for Claude

- **Found:** by reading our own code again, before it was committed.
- **What happened:** the MCP server turned a draft into JSON and then removed contact details. In JSON a line break is written as `\n`. The letter `n` then stands right before a phone number on a new line, and our filter only looks for a number that does not follow a letter.
- **Fix:** every text is cleaned before it becomes JSON. Guarded by `test_text_from_outside_is_cleaned_and_cannot_leave_its_block`, which has a phone number on a new line.

## 2026-12-25: The containers did not start from a temporary folder

- **What happened:** for a test we copied the repository to the temporary folder of Windows and ran `docker compose up`. The images were built within a minute, but creating the backend container did not finish in ten minutes.
- **Evidence:** the backend is the first container that uses folders of the computer. A container with one folder from that place got no further in 25 seconds. The same folder inside the repository took 1 second, and everything started in 27 seconds there.
- **What we do not know:** why Docker Desktop cannot use that place. Nothing in Draftline was changed, and no test guards this.
