import re
from pathlib import Path

import pytest

from draftline.core.redaction import redact_text
from draftline.ted.xml import NoticeError
from draftline.workflows.leads.award import make_fixture, parse_award, possible_names

ROOT = Path(__file__).parents[3]
FIXTURES = sorted((ROOT / "fixtures" / "awards").glob("*.xml"))
PRIVATE = re.compile(
    r"<(?:\w+:)?(?:Contact|Telephone|Telefax|ElectronicMail|UltimateBeneficialOwner"
    r"|FirstName|FamilyName|StreetName|EndpointID|URI|WebsiteURI)\b"
)


def xml(name: str) -> str:
    return (ROOT / "fixtures" / "awards" / f"{name}.xml").read_text(encoding="utf-8")


@pytest.mark.parametrize("path", FIXTURES, ids=lambda p: p.stem)
def test_a_fixture_has_no_contact_details(path: Path) -> None:
    award = parse_award(path.read_bytes())

    assert not PRIVATE.search(path.read_text(encoding="utf-8"))
    for lot in award.lots:
        for segment in (*award.segments, *lot.segments):
            assert redact_text(segment.text) == segment.text


def test_a_real_award_is_read_correctly() -> None:
    award = parse_award(xml("887928-2026").encode())
    lot = award.lot("lot-0")

    assert [(c.name, c.country) for c in award.buyers] == [("Waterschap Hunze en Aa's", "NL")]
    assert [(w.name, w.registration) for w in lot.winners] == [("Flowserve", "NL:20052878")]
    assert lot.value is not None
    assert (int(lot.value.amount), lot.value.currency) == (2468500, "EUR")
    assert lot.countries == ["NL"]


def test_every_winner_of_a_shared_lot_is_found() -> None:
    lot = parse_award(xml("667772-2026").encode()).lot("lot-1")

    assert [winner.name for winner in lot.winners] == [
        "AGILENT TECHNOLOGIES BELGIUM NV", "BUSCH NV", "OMEGA PHYSICS",
    ]  # fmt: skip


def test_a_lot_that_nobody_won_has_no_winner() -> None:
    closed = xml("887928-2026").replace(">selec-w<", ">clos-nw<")

    assert parse_award(closed.encode()).lot("lot-0").winners == []


def test_a_phone_number_in_the_number_field_is_not_published() -> None:
    fixture = make_fixture(
        xml("887928-2026").replace(">20052878<", ">+31 6 12345678<").encode(), "887928-2026"
    )

    assert b"12345678" not in fixture
    assert parse_award(fixture).lot("lot-0").winners[0].registration is None


def test_a_name_is_one_line_without_hidden_characters() -> None:
    changed = xml("887928-2026").replace(">Flowserve<", ">Flow\u200bserve\n  B.V.<")

    assert parse_award(changed.encode()).lot("lot-0").winners[0].name == "Flowserve B.V."


def test_a_person_checks_winners_without_a_legal_form() -> None:
    assert "winner: Flowserve" in possible_names(xml("887928-2026").encode())


def test_a_tender_is_not_an_award() -> None:
    tender = (ROOT / "fixtures" / "ted" / "886473-2026.xml").read_bytes()

    with pytest.raises(NoticeError, match="not a ContractAwardNotice"):
        parse_award(tender)
    with pytest.raises(NoticeError, match="no lot-9"):
        parse_award(xml("887928-2026").encode()).lot("lot-9")
