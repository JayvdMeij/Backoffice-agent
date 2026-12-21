from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from draftline.core.evals.cases import EvalCase, load_cases
from draftline.core.evals.harness import run_eval
from draftline.core.evals.report import (
    CaseResult,
    EvalMeta,
    EvalReport,
    load_report,
    regressions,
    save_report,
    to_markdown,
)
from draftline.core.evals.scoring import Score
from draftline.core.llm.budget import Budget
from draftline.core.llm.request import LlmReply, LlmRequest
from draftline.workflows.example import workflow
from draftline.workflows.example.workflow import TRIAGE
from tests.fakes import FakeBackend, reply

EVALS = Path(__file__).parents[3] / "evals"
META = EvalMeta(
    workflow="example",
    workflow_version="1",
    mode="mock",
    model="claude-opus-5-5",
    commit="abc",
    created_at=datetime(2026, 12, 21, tzinfo=UTC),
)
WRONG = '{"summary": "x", "urgency": "low", "site": null, "pump_id": null, "missing": []}'


@pytest.fixture
def cases() -> list[EvalCase]:
    return load_cases(EVALS / "example" / "cases")


def result(case_id: str, *passed: bool, error: str | None = None) -> CaseResult:
    return CaseResult(
        id=case_id,
        category="relevant",
        as_of=date(2026, 12, 21),
        scores=[Score(check="fields.x", passed=p) for p in passed],
        error=error,
    )


def report(*cases: CaseResult) -> EvalReport:
    return EvalReport(meta=META, prompts={"p.v1": "abc"}, cost_usd=Decimal(0), cases=[*cases])


def test_wrong_answers_lower_the_score(cases: list[EvalCase]) -> None:
    measured = run_eval(
        workflow, cases, FakeBackend(lambda _: reply(WRONG)), Budget(Decimal(0)), META
    )

    passed = {case.id for case in measured.cases if case.passed}
    assert passed == {"not-relevant-canteen"}
    assert measured.prompts == {"triage.v1": TRIAGE.prompt.hash}


def test_a_crash_is_a_failed_case_and_does_not_stop_the_others(cases: list[EvalCase]) -> None:
    def answer(request: LlmRequest) -> LlmReply:
        if "canteen" in request.user:
            raise RuntimeError("boom, mail anna@example.com")
        return reply(WRONG)

    measured = run_eval(workflow, cases, FakeBackend(answer), Budget(Decimal(0)), META)

    assert len(measured.cases) == len(cases)
    [crashed] = measured.errors
    assert (crashed.id, crashed.passed) == ("not-relevant-canteen", False)
    assert crashed.error == "RuntimeError: boom, mail [email]"


def test_all_cases_share_one_budget(cases: list[EvalCase]) -> None:
    # Each call reserves 2000 * $20 / 1M = $0.04 and really costs that much.
    backend = FakeBackend(
        lambda _: reply(WRONG, tokens=(0, 2000)), costs_money=True, input_tokens=0
    )
    budget = Budget(Decimal("0.10"))

    measured = run_eval(workflow, cases, backend, budget, META)

    assert len(backend.requests) == 2
    assert measured.cost_usd == Decimal("0.08")
    assert len(measured.errors) == 3


def test_equal_or_better_is_no_regression() -> None:
    before = report(result("a", True), result("b", False))

    assert regressions(before, before) == []
    assert regressions(before, report(result("a", True), result("b", True))) == []


def test_a_lower_score_a_crash_and_a_missing_case_are_regressions() -> None:
    before = report(result("a", True), result("b", True))

    lower = regressions(before, report(result("a", True), result("b", False)))
    crash = regressions(before, report(result("a", True), result("b", error="boom")))
    missing = regressions(before, report(result("a", True)))

    assert "all cases went from 100% to 50%" in lower
    assert "all cases went from 100% to 50%" in crash
    assert missing == ["case b is missing"]


def test_a_new_difficult_case_is_not_a_regression() -> None:
    before = report(result("a", True))

    assert regressions(before, report(result("a", True), result("new", False))) == []


def test_a_changed_prompt_needs_a_new_live_baseline() -> None:
    live = META.model_copy(update={"mode": "live"})
    before = report(result("a", True)).model_copy(update={"meta": live})
    changed = report(result("a", True)).model_copy(update={"prompts": {"p.v1": "other"}})

    assert regressions(before, report(result("a", True))) == []
    [problem] = regressions(before, changed)
    assert "prompt p.v1 changed" in problem


def test_a_report_survives_saving(tmp_path: Path) -> None:
    original = report(result("a", True, False), result("b", error="boom"))

    path = save_report(original, tmp_path)

    assert load_report(path) == original
    text = path.with_suffix(".md").read_text(encoding="utf-8")
    assert text == to_markdown(original)
    assert "0 of 2 cases passed" in text
    assert "crashed: boom" in text
