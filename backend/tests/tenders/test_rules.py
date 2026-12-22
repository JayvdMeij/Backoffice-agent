"""Every cell of the decision table in docs/design.md."""

from collections.abc import Sequence
from datetime import date, timedelta
from typing import get_args

import pytest

from draftline.core.drafts import SourceRef
from draftline.ted.xml import Value
from draftline.workflows.tenders import rules
from draftline.workflows.tenders.notice import Lot, Notice
from draftline.workflows.tenders.schemas import (
    Assessment,
    Contradiction,
    CoreWork,
    Criterion,
    Decision,
    DemandedPaper,
    ExcludedWork,
    Finding,
    LotAssessment,
    LotResult,
    StatedValue,
    Status,
)
from tests.tenders.build import AS_OF, PROFILE, euro, lot, notice

SOURCE = SourceRef(segment_id="lot-1.title", quote="Pumps")
INVENTED = SourceRef(segment_id="lot-1.title", quote="Trains")
TEXTS = {
    "notice.description.1": "Expected value EUR 325.000,-. Turnover of 5 miljoen.",
    "lot-1.title": "Pumps",
}


def paper(
    status: str = "held", holder: str = "company", source: SourceRef = SOURCE
) -> DemandedPaper:
    data = {"name": "VCA", "holder": holder, "status": status, "reason": "r"}
    return DemandedPaper.model_validate(data | {"source": source.model_dump()})


def status(criterion: str, tested: Lot, whole: Notice | None = None) -> str | None:
    findings = rules.check_fields(whole or notice(tested), tested, PROFILE, AS_OF)
    return next((f.status for f in findings if f.criterion == criterion), None)


def assess(
    core: str = "our_pumps",
    excluded: str = "none",
    papers: Sequence[DemandedPaper] = (),
    source: SourceRef = SOURCE,
) -> LotAssessment:
    sources = [source.model_dump()]
    return LotAssessment(
        lot_id="lot-1",
        core_work=CoreWork.model_validate({"answer": core, "reason": "r", "sources": sources}),
        excluded_work=ExcludedWork.model_validate(
            {"answer": excluded, "reason": "r", "sources": sources if excluded != "none" else []}
        ),
        papers=list(papers),
    )


def decision(
    tested: Lot,
    assessment: LotAssessment | None = None,
    contradictions: list[Contradiction] | None = None,
) -> Decision:
    fields = rules.check_fields(notice(tested), tested, PROFILE, AS_OF)
    findings = rules.combine(fields, assessment or assess(), contradictions or [], TEXTS)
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
        ([], "go"),
        ([paper("held")], "go"),
        ([paper("not_held")], "no_go"),
        ([paper("alternative_accepted")], "needs_human"),
        ([paper("unclear")], "needs_human"),
        ([paper("not_held", "staff"), paper("unclear", "staff")], "go"),
        ([paper("held"), paper("not_held", "staff")], "go"),
        ([paper("held"), paper("unclear")], "needs_human"),
        ([paper("unclear"), paper("not_held"), paper("held")], "no_go"),
    ],
)
def test_credentials(papers: list[DemandedPaper], expected: str) -> None:
    assert decision(lot(), assess(papers=papers)) == expected


@pytest.mark.parametrize(
    "assessment",
    [
        assess(source=INVENTED),
        assess(core="not_about_pumps", source=INVENTED),
        assess(excluded="entirely", source=INVENTED),
        assess(papers=[paper("held", source=INVENTED)]),
        assess(papers=[paper("not_held", source=INVENTED)]),
    ],
)
def test_an_invented_quote_goes_to_a_person(assessment: LotAssessment) -> None:
    assert decision(lot(), assessment) == "needs_human"


def test_a_judgement_without_a_source_goes_to_a_person() -> None:
    assessment = assess()
    assessment = assessment.model_copy(
        update={"core_work": assessment.core_work.model_copy(update={"sources": []})}
    )

    assert decision(lot(), assessment) == "needs_human"


def stated(
    amount: int, lot_id: str | None = "lot-1", quote: str = "Expected value EUR 325.000,-"
) -> StatedValue:
    source = SourceRef(segment_id="notice.description.1", quote=quote)
    return StatedValue(lot_id=lot_id, amount=amount, currency="EUR", source=source)


def test_a_value_in_the_text_fills_an_empty_field() -> None:
    filled, sources = rules.add_stated_values(notice(lot(value=None)), [stated(325_000)], TEXTS)

    assert filled.lots[0].value == euro(325_000)
    assert sources["lot-1"].quote == "Expected value EUR 325.000,-"


@pytest.mark.parametrize(
    "item",
    [
        stated(900_000),
        stated(325_000, quote="Expected value of 325.000"),
        stated(0, quote="000"),
        stated(1, quote="1"),
    ],
)
def test_a_value_without_evidence_is_ignored(item: StatedValue) -> None:
    filled, sources = rules.add_stated_values(notice(lot(value=None)), [item], TEXTS)

    assert (filled.lots[0].value, sources) == (None, {})


@pytest.mark.parametrize("known", [notice(lot()), notice(lot(value=None), value=euro(100_000))])
def test_a_fixed_field_always_wins(known: Notice) -> None:
    assert rules.add_stated_values(known, [stated(325_000)], TEXTS) == (known, {})


def test_a_stated_total_is_for_all_lots() -> None:
    lots = lot(value=None), lot(id="lot-2", value=None)

    filled, sources = rules.add_stated_values(notice(*lots), [stated(325_000, None)], TEXTS)

    assert (filled.value, [x.value for x in filled.lots]) == (euro(325_000), [None, None])
    assert set(sources) == {"lot-1", "lot-2"}


def test_each_lot_keeps_its_own_stated_value() -> None:
    lots = lot(value=None), lot(id="lot-2", value=None)

    filled, _ = rules.add_stated_values(notice(*lots), [stated(325_000, "lot-2")], TEXTS)

    assert [x.value for x in filled.lots] == [None, euro(325_000)]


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

    assert rules.decide(rules.combine(fields, None, [], TEXTS), PROFILE) == "needs_human"


def test_every_criterion_gets_a_finding() -> None:
    fields = rules.check_fields(notice(), lot(), PROFILE, AS_OF)

    found = [f.criterion for f in rules.combine(fields, assess(), [], TEXTS)]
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
    lots = [assess(core, excluded, [paper("not_held")]) for core, excluded in answers]
    assessment = Assessment(
        summary="s",
        lots=lots,
        requirements=[],
        stated_values=[],
        contradictions=[],
        suspicious_text=[],
    )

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

    for table in (rules._CORE_WORK, rules._EXCLUDED_WORK, rules._PAPERS):
        assert set(table.values()) <= known
    assert set(rules._CORE_WORK) == set(get_args(CoreWork.model_fields["answer"].annotation))
    assert set(rules._EXCLUDED_WORK) == set(
        get_args(ExcludedWork.model_fields["answer"].annotation)
    )
    assert set(rules._PAPERS) == set(get_args(DemandedPaper.model_fields["status"].annotation))
