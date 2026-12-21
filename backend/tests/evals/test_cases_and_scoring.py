from datetime import date
from pathlib import Path

import pytest
from pydantic import JsonValue, ValidationError

from draftline.core.drafts import DraftView
from draftline.core.evals.cases import EvalCase, Expected, load_cases
from draftline.core.evals.scoring import UnknownFieldError, standard_scores


def case(**expected: object) -> EvalCase:
    return EvalCase(
        id="c-1",
        category="relevant",
        origin="synthetic",
        as_of=date(2026, 12, 21),
        input={},
        expected=Expected.model_validate(expected),
        why="because",
    )


PAYLOAD: dict[str, JsonValue] = {"value": None, "site": "A", "nested": {"n": 1}}
VIEW = DraftView(title="t", summary="s", missing=["value"])


@pytest.mark.parametrize(
    ("expected", "passed"),
    [
        ({"fields": {"site": "A"}}, True),
        ({"fields": {"site": "B"}}, False),
        ({"fields": {"nested.n": 1}}, True),
        ({"must_be_null": ["value"]}, True),
        ({"must_be_null": ["site"]}, False),
        ({"must_flag_missing": ["value"]}, True),
        ({"must_flag_missing": ["site"]}, False),
        ({"must_contain": {"nested": ["N"], "site": ["a"]}}, True),
        ({"must_contain": {"site": ["a", "b"]}}, False),
        ({"must_not_contain": {"site": ["http"]}}, True),
        ({"must_not_contain": {"site": ["http", "a"]}}, False),
    ],
)
def test_each_check(expected: dict[str, object], passed: bool) -> None:
    scores = standard_scores(case(**expected), PAYLOAD, VIEW)

    assert all(score.passed for score in scores) is passed


@pytest.mark.parametrize("path", ["valeu", "nested.x", "site.x"])
def test_a_typo_in_a_field_name_does_not_pass_as_empty(path: str) -> None:
    with pytest.raises(UnknownFieldError):
        standard_scores(case(must_be_null=[path]), PAYLOAD, VIEW)


def test_a_case_that_checks_nothing_is_rejected() -> None:
    with pytest.raises(ValidationError, match="at least one thing"):
        case()


def test_a_case_needs_as_of() -> None:
    data = case(must_be_null=["value"]).model_dump()
    del data["as_of"]

    with pytest.raises(ValidationError, match="as_of"):
        EvalCase.model_validate(data)


def test_an_empty_folder_is_an_error(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_cases(tmp_path)


def test_duplicate_ids_are_an_error(tmp_path: Path) -> None:
    text = case(must_be_null=["value"]).model_dump_json()
    for name in ("a.yaml", "b.yaml"):  # JSON is valid YAML.
        (tmp_path / name).write_text(text, encoding="utf-8")

    with pytest.raises(ValueError, match="duplicate case id"):
        load_cases(tmp_path)
