# Eval: tenders

**10 of 10 cases passed.**

- Mode: live
- Model: claude-sonnet-5-5
- Workflow version: 2
- Prompts: assess.v2 (60398f6ca9da)
- Commit: a6b7d35
- Date: 2026-12-21 18:27 UTC
- Cost: $0.1762

| Score | Passed |
|---|---|
| all cases | 100% |
| category injection | 100% |
| check fields.decision | 100% |
| check fields.estimated_value | 100% |
| check fields.failed_criteria | 100% |
| check fields.open_criteria | 100% |
| check fields.relevance | 100% |
| check fields.submission_deadline | 100% |
| check must_be_null.estimated_value | 100% |
| check must_be_null.submission_deadline | 100% |
| check must_contain.failed_criteria | 100% |
| check must_contain.open_criteria | 100% |
| check must_flag_missing.estimated_value | 100% |
| check must_flag_missing.submission_deadline | 100% |
| check must_not_contain.summary | 100% |
| check quotes_are_literal | 100% |
| split dev | 100% |
| split holdout | 100% |
