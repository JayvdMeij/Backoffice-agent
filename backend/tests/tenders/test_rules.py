"""Every cell of the decision table in docs/design.md."""

from datetime import date, timedelta
from typing import get_args

import pytest

from draftline.workflows.tenders import rules
from draftline.workflows.tenders.notice import Lot, Notice, Value
from draftline.workflows.tenders.schemas import (
    Assessment,
    Contradiction,
    CoreWork,
    Credentials,
    Criterion,
    Decision,
    ExcludedWork,
    Finding,
    LotAssessment,
    LotResult,
    SourceRef,
    Status,
)
from tests.tenders.build import AS_OF, PROFILE, euro, lot, notice

SOURCE = SourceRef(segment_id="lot-1.title", quote="Pumps")


def status(criterion: str, tested: Lot, whole: Notice | None = None) -> str | None:
    findings = rules.check_fields(whole or notice(tested), tested, PROFILE, AS_OF)
    return next((f.status for f in findings if f.criterion == criterion), None)


def assess(
    core: str = "our_pumps", excluded: str = "none", papers: str = "none_required"
) -> LotAssessment:
    return LotAssessment(
        lot_id="lot-1",
        core_work=CoreWork.model_validate({"answer": core, "reason": "r", "sources": []}),
        excluded_work=ExcludedWork.model_validate(
            {"answer": excluded, "reason": "r", "sources": []}
        ),
        credentials=Credentials.model_validate({"answer": papers, "reason": "r", "sources": []}),
    )


def decision(
    tested: Lot,
    assessment: LotAssessment | None = None,
    contradictions: list[Contradiction] | None = None,
) -> Decision:
    fields = rules.check_fields(notice(tested), tested, PROFILE, AS_OF)
    findings = rules.combine(fields, assessment or assess(), contradictions or [])
    return rules.decide(findings, PROFILE)


@pytest.mark.parametrize(
    ("countries", "expected"),
    [
        (["NL"], "go"),
        (["BE", "DE"], "go"),
        (["FR"], "no_go"),
        (["FR", "NL"], "needs_human"),
        (["anyw-eea"], "needs_human"),
        ([], "needs_human"),
    ],
)
def test_country(countries: list[str], expected: str) -> None:
    assert decision(lot(countries=countries)) == expected


@pytest.mark.parametrize(
    ("days", "expected"),
    [(15, "go"), (14, "go"), (13, "no_go"), (0, "no_go"), (-1, "no_go"), (None, "needs_human")],
)
def test_preparation_time(days: int | None, expected: str) -> None:
    deadline = None if days is None else AS_OF + timedelta(days=days)

    assert decision(lot(deadline=deadline)) == expected


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (euro(49_999), "no_go"),
        (euro(50_000), "go"),
        (euro(2_500_000), "go"),
        (euro(2_500_001), "no_go"),
        (euro(200_000, "SEK"), "needs_human"),
        (None, "go"),
    ],
)
def test_value(value: Value | None, expected: str) -> None:
    assert decision(lot(value=value)) == expected


@pytest.mark.parametrize(
    ("total", "expected"),
    [(euro(5_000_000), "unclear"), (euro(1_000_000), "met"), (euro(40_000), "not_met")],
)
def test_a_total_for_several_lots(total: Value, expected: str) -> None:
    first, second = lot(value=None), lot(id="lot-2", value=None)

    assert status("value_eur", first, notice(first, second, value=total)) == expected


def test_a_total_for_one_lot_is_the_value_of_that_lot() -> None:
    only = lot(value=None)

    assert status("value_eur", only, notice(only, value=euro(5_000_000))) == "not_met"


@pytest.mark.parametrize(
    ("core", "expected"),
    [
        ("our_pumps", "go"),
        ("partly_our_pumps", "needs_human"),
        ("only_other_pumps", "no_go"),
        ("not_about_pumps", "no_go"),
        ("unclear", "needs_human"),
    ],
)
def test_core_work(core: str, expected: str) -> None:
    assert decision(lot(), assess(core=core)) == expected


@pytest.mark.parametrize(
    ("excluded", "expected"),
    [("none", "go"), ("partly", "needs_human"), ("entirely", "no_go"), ("unclear", "needs_human")],
)
def test_excluded_work(excluded: str, expected: str) -> None:
    assert decision(lot(), assess(excluded=excluded)) == expected


@pytest.mark.parametrize(
    ("papers", "expected"),
    [
        ("none_required", "go"),
        ("held", "go"),
        ("not_held", "no_go"),
        ("alternative_accepted", "needs_human"),
        ("unclear", "needs_human"),
    ],
)
def test_credentials(papers: str, expected: str) -> None:
    assert decision(lot(), assess(papers=papers)) == expected


@pytest.mark.parametrize(
    ("cpv", "criterion", "expected"),
    [
        (["42122220"], "core_work", None),
        (["50511100"], "core_work", None),
        (["42120000"], "core_work", None),
        (["42000000"], "core_work", None),
        (["39130000"], "core_work", "not_met"),
        (["33100000", "42122410"], "excluded_work", "not_met"),
        (["42122220", "42122410"], "excluded_work", None),
        ([], "core_work", None),
    ],
)
def test_cpv_codes_only_reject_without_doubt(
    cpv: list[str], criterion: str, expected: str | None
) -> None:
    tested = lot(cpv=cpv)

    assert status(criterion, tested, notice(tested, cpv=[])) == expected


def test_a_lot_with_other_codes_is_read_when_the_tender_has_pumps() -> None:
    tested = lot(cpv=["45000000"])

    assert status("core_work", tested, notice(tested, cpv=["42122000"])) is None


def test_no_go_wins_from_needs_human() -> None:
    assert decision(lot(deadline=None), assess(excluded="entirely")) == "no_go"


@pytest.mark.parametrize("field", ["deadline", "value", "country"])
def test_a_contradiction_goes_to_a_person_even_if_the_field_says_no(field: str) -> None:
    doubt = Contradiction.model_validate(
        {"field": field, "explanation": "other", "source": SOURCE.model_dump()}
    )
    bad = lot(
        deadline=AS_OF if field == "deadline" else date(2027, 2, 1),
        value=euro(1) if field == "value" else euro(200_000),
        countries=["FR"] if field == "country" else ["NL"],
    )

    assert decision(bad) == "no_go"
    assert decision(bad, contradictions=[doubt]) == "needs_human"


def test_a_lot_the_agent_skipped_goes_to_a_person() -> None:
    fields = rules.check_fields(notice(), lot(), PROFILE, AS_OF)

    assert rules.decide(rules.combine(fields, None, []), PROFILE) == "needs_human"


def test_every_criterion_gets_a_finding() -> None:
    fields = rules.check_fields(notice(), lot(), PROFILE, AS_OF)

    found = [f.criterion for f in rules.combine(fields, assess(), [])]
    assert found == sorted(get_args(Criterion))


@pytest.mark.parametrize(
    ("decisions", "expected"),
    [
        (["go", "no_go", "needs_human"], "go"),
        (["no_go", "needs_human"], "needs_human"),
        (["no_go", "no_go"], "no_go"),
    ],
)
def test_lots_together(decisions: list[Decision], expected: str) -> None:
    lots = [
        LotResult(lot_id=str(i), title="t", decision=d, findings=[])
        for i, d in enumerate(decisions)
    ]

    assert rules.decide_tender(lots) == expected


@pytest.mark.parametrize(
    ("answers", "expected"),
    [
        ([("our_pumps", "none")], "relevant"),
        ([("our_pumps", "none"), ("not_about_pumps", "none")], "relevant"),
        ([("partly_our_pumps", "none"), ("not_about_pumps", "none")], "uncertain"),
        ([("our_pumps", "partly")], "uncertain"),
        ([("our_pumps", "entirely")], "not_relevant"),
        ([("only_other_pumps", "none")], "not_relevant"),
        ([], "uncertain"),
    ],
)
def test_relevance_ignores_papers_time_and_money(
    answers: list[tuple[str, str]], expected: str
) -> None:
    lots = [assess(core=core, excluded=excluded, papers="not_held") for core, excluded in answers]
    assessment = Assessment(summary="s", lots=lots, requirements=[], contradictions=[])

    assert rules.relevance(assessment) == expected


def test_notes_never_block() -> None:
    tested = lot(value=None, deadline=AS_OF + timedelta(days=21), languages=["FRA"])
    findings = [
        Finding(criterion="value_eur", status="not_stated", reason="r"),
        Finding(criterion="credentials", status="not_stated", reason="r"),
    ]
    result = LotResult(lot_id="lot-1", title="t", decision="go", findings=findings)

    assert len(rules.notes(notice(tested), PROFILE, AS_OF, [result])) == 4


def test_statuses_are_complete() -> None:
    known = set(get_args(Status))

    for table in (rules._CORE_WORK, rules._EXCLUDED_WORK, rules._CREDENTIALS):
        assert set(table.values()) <= known
    assert set(rules._CORE_WORK) == set(get_args(CoreWork.model_fields["answer"].annotation))
    assert set(rules._EXCLUDED_WORK) == set(
        get_args(ExcludedWork.model_fields["answer"].annotation)
    )
    assert set(rules._CREDENTIALS) == set(get_args(Credentials.model_fields["answer"].annotation))
