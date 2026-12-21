from datetime import date
from pathlib import Path
from uuid import uuid4

import pytest

from draftline.core.context import ActionContext
from draftline.core.drafts import issue_approved_draft
from draftline.core.evals.cases import EvalCase, load_cases
from draftline.workflows.example import workflow
from draftline.workflows.example.schemas import WorkOrder

CASES = load_cases(Path(__file__).parents[2] / "evals" / "example" / "cases")


def order(**changes: object) -> WorkOrder:
    data = {"summary": "s", "urgency": "low", "site": None, "pump_id": "P-1", "missing": ["site"]}
    return WorkOrder.model_validate(data | changes)


def test_the_approved_order_is_written_to_the_outbox(tmp_path: Path) -> None:
    draft_id = uuid4()
    approved = issue_approved_draft(draft_id, order(), "rita")

    result = workflow.execute(
        approved, ActionContext(as_of=date(2026, 12, 21), outbox=tmp_path / "outbox")
    )

    [path] = (tmp_path / "outbox").iterdir()
    assert path.name == result.reference == f"work-order-{draft_id}.json"
    assert WorkOrder.model_validate_json(path.read_text(encoding="utf-8")) == order()


def test_the_view_shows_what_is_missing() -> None:
    assert workflow.to_view(order()).missing == ["site"]


@pytest.mark.parametrize(("missing", "passed"), [(["site"], True), (["site", "pump_id"], False)])
def test_a_field_cannot_be_filled_and_missing(missing: list[str], passed: bool) -> None:
    [score] = workflow.score(CASES[0], order(missing=missing))

    assert score.passed is passed


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.id)
def test_every_case_has_valid_input(case: EvalCase) -> None:
    workflow.input_model.model_validate(case.input)


def test_every_category_has_a_case() -> None:
    assert len({case.category for case in CASES}) == 5
