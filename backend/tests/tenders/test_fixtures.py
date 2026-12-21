"""The saved notices and eval cases are correct, complete and free of contact details."""

import re
from datetime import date
from pathlib import Path

import pytest

from draftline.core.evals.cases import EvalCase, load_cases
from draftline.core.redaction import redact_text
from draftline.workflows.tenders.notice import parse_notice
from draftline.workflows.tenders.schemas import TenderDraft, TenderInput

ROOT = Path(__file__).parents[3]
FIXTURES = sorted((ROOT / "fixtures" / "ted").glob("*.xml"))
CASES = load_cases(ROOT / "evals" / "tenders" / "cases")

# Elements with people, addresses or internal references. Our parser does not read them.
PRIVATE = re.compile(
    r"<(?:\w+:)?(?:Contact|Telephone|Telefax|ElectronicMail|UltimateBeneficialOwner"
    r"|FirstName|FamilyName|StreetName|EndpointID|URI|WebsiteURI|CompanyID)\b"
)


@pytest.mark.parametrize("path", FIXTURES, ids=lambda p: p.stem)
def test_a_fixture_has_no_contact_details(path: Path) -> None:
    text = path.read_text(encoding="utf-8")

    assert not PRIVATE.search(text)
    for segment in parse_notice(path.read_bytes()).all_segments():
        assert redact_text(segment.text) == segment.text


def test_a_real_notice_is_read_correctly() -> None:
    notice = parse_notice((ROOT / "fixtures" / "ted" / "886473-2026.xml").read_bytes())

    assert (notice.number, notice.buyer) == ("886473-2026", "Aquafin NV")
    assert (notice.value, [lot.value for lot in notice.lots]) == (None, [None, None])
    assert [lot.deadline for lot in notice.lots] == [date(2027, 1, 4)] * 2
    assert [lot.countries for lot in notice.lots] == [["BE"], ["BE"]]
    criteria = next(s for s in notice.lots[0].segments if s.id == "lot-1.selection-criteria.2")
    assert "klasse 4" in criteria.text


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.id)
def test_a_case_is_usable(case: EvalCase) -> None:
    item = TenderInput.model_validate(case.input)
    assert item.fixture, "evals must never use the network"
    notice = parse_notice((ROOT / "fixtures" / "ted" / item.fixture).read_bytes())

    assert case.as_of == notice.published
    checked = {*case.expected.fields, *case.expected.must_be_null, *case.expected.must_contain}
    assert checked <= set(TenderDraft.model_fields)
    assert "decision" in case.expected.fields


def test_every_fixture_is_used() -> None:
    assert {path.name for path in FIXTURES} == {case.input["fixture"] for case in CASES}


def test_the_set_is_balanced() -> None:
    assert len(CASES) >= 30
    for split in ("dev", "holdout"):
        assert {case.category for case in CASES if case.split == split} == {
            "relevant", "not_relevant", "borderline", "missing_info", "injection",
        }  # fmt: skip


def test_a_notice_is_never_in_both_splits() -> None:
    """Otherwise a variant in dev would teach us the answer to a holdout case."""
    splits: dict[str, set[str]] = {}
    for case in CASES:
        number = str(case.input["fixture"])[: len("886473-2026")]
        splits.setdefault(number, set()).add(case.split)

    assert all(len(found) == 1 for found in splits.values())
