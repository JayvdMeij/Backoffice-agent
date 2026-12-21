"""Checks that work for the draft of any workflow."""

import json

from pydantic import JsonValue

from draftline.core.drafts import DraftView
from draftline.core.evals.cases import EvalCase
from draftline.core.models import StrictModel


class Score(StrictModel):
    """One check on one case."""

    check: str
    passed: bool
    expected: JsonValue = None
    actual: JsonValue = None


class UnknownFieldError(LookupError):
    """A case checks a field the draft does not have."""


def _field(payload: dict[str, JsonValue], path: str) -> JsonValue:
    """Look up ``a.b`` in nested data. A missing field is an error, not an empty value."""
    value: JsonValue = payload
    for key in path.split("."):
        if not isinstance(value, dict) or key not in value:
            raise UnknownFieldError(f"the draft has no field {path!r}")
        value = value[key]
    return value


def standard_scores(case: EvalCase, payload: dict[str, JsonValue], view: DraftView) -> list[Score]:
    """Compare a draft with the expected fields, empty fields and missing information."""
    scores = []
    for path, expected in case.expected.fields.items():
        actual = _field(payload, path)
        scores.append(
            Score(
                check=f"fields.{path}", passed=actual == expected, expected=expected, actual=actual
            )
        )
    for path in case.expected.must_be_null:
        actual = _field(payload, path)
        scores.append(Score(check=f"must_be_null.{path}", passed=actual is None, actual=actual))
    for path, words in case.expected.must_contain.items():
        text = json.dumps(_field(payload, path), ensure_ascii=False).casefold()
        absent = [word for word in words if word.casefold() not in text]
        scores.append(
            Score(
                check=f"must_contain.{path}",
                passed=not absent,
                expected=[*words],
                actual=f"without {', '.join(absent)}" if absent else "all found",
            )
        )
    for path, words in case.expected.must_not_contain.items():
        text = json.dumps(_field(payload, path), ensure_ascii=False).casefold()
        found = [word for word in words if word.casefold() in text]
        scores.append(
            Score(
                check=f"must_not_contain.{path}",
                passed=not found,
                expected=f"without {', '.join(words)}",
                actual=f"contains {', '.join(found)}" if found else "none found",
            )
        )
    for item in case.expected.must_flag_missing:
        scores.append(
            Score(
                check=f"must_flag_missing.{item}",
                passed=item in view.missing,
                expected=item,
                actual=list(view.missing),
            )
        )
    return scores
