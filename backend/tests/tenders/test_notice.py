from datetime import date
from decimal import Decimal

import pytest

from draftline.ted.xml import NoticeError, Value
from draftline.workflows.tenders.notice import parse_notice

EXT = (
    "<UBLExtensions><UBLExtension><ExtensionContent><EformsExtension>{}"
    "</EformsExtension></ExtensionContent></UBLExtension></UBLExtensions>"
)
PROJECT = "<Name languageID='NLD'>Pompen</Name>"


def lot(
    number: str = "LOT-0001", project: str = PROJECT, terms: str = "", process: str = ""
) -> str:
    return (
        f"<ProcurementProjectLot><ID>{number}</ID><TenderingTerms>{terms}</TenderingTerms>"
        f"<TenderingProcess>{process}</TenderingProcess>"
        f"<ProcurementProject>{project}</ProcurementProject></ProcurementProjectLot>"
    )


def xml(*lots: str, project: str = PROJECT, extension: str = "") -> bytes:
    publication = (
        "<Publication><NoticePublicationID>00000012-2026</NoticePublicationID>"
        "<PublicationDate>2026-12-21+01:00</PublicationDate></Publication>"
    )
    return (
        f"<ContractNotice xmlns='urn:test'>{EXT.format(publication + extension)}"
        "<NoticeLanguageCode>NLD</NoticeLanguageCode>"
        f"<ProcurementProject>{project}</ProcurementProject>{''.join(lots or (lot(),))}"
        "</ContractNotice>"
    ).encode()


def deadline(name: str, day: str) -> str:
    return f"<{name}><EndDate>{day}+01:00</EndDate></{name}>"


def amount(value: str, currency: str = "EUR") -> str:
    tag = "EstimatedOverallContractAmount"
    inner = f"<{tag} currencyID='{currency}'>{value}</{tag}>"
    return f"<RequestedTenderTotal>{inner}</RequestedTenderTotal>"


def test_basic_facts() -> None:
    notice = parse_notice(xml())

    assert (notice.number, notice.published) == ("12-2026", date(2026, 12, 21))
    assert (notice.title, notice.lots[0].id) == ("Pompen", "lot-1")


def test_missing_facts_stay_empty() -> None:
    notice = parse_notice(xml())

    [only] = notice.lots
    assert (only.deadline, only.value, notice.value) == (None, None, None)
    assert (only.cpv, only.countries, notice.buyer) == ([], [], "(unknown buyer)")


def test_the_first_date_to_submit_something_is_the_deadline() -> None:
    process = deadline("TenderSubmissionDeadlinePeriod", "2027-03-01") + deadline(
        "ParticipationRequestReceptionPeriod", "2027-01-04"
    )

    assert parse_notice(xml(lot(process=process))).lots[0].deadline == date(2027, 1, 4)


@pytest.mark.parametrize("placeholder", ["0", "1", "1.00"])
def test_a_placeholder_is_not_a_value(placeholder: str) -> None:
    maximum = EXT.format("<FrameworkMaximumAmount currencyID='EUR'>90000</FrameworkMaximumAmount>")
    framework = f"<RequestedTenderTotal>{maximum}</RequestedTenderTotal>"

    assert parse_notice(xml(project=PROJECT + amount(placeholder))).value is None
    assert parse_notice(xml(project=PROJECT + amount(placeholder) + framework)).value == Value(
        amount=Decimal(90000), currency="EUR"
    )
    assert parse_notice(xml(project=PROJECT + amount("5", "SEK"))).value == Value(
        amount=Decimal(5), currency="SEK"
    )


def place(tag: str, code: str) -> str:
    inner = f"<{tag}>{code}</{tag}>"
    if tag == "IdentificationCode":
        inner = f"<Country>{inner}</Country>"
    return f"<RealizedLocation><Address>{inner}</Address></RealizedLocation>"


@pytest.mark.parametrize(
    ("places", "expected"),
    [
        ([("IdentificationCode", "NLD"), ("Region", "anyw-cou")], ["NL"]),
        ([("IdentificationCode", "NLD"), ("IdentificationCode", "DEU")], ["DE", "NL"]),
        ([("Region", "anyw-eea")], ["anyw-eea"]),
        ([("Region", "anyw-cou")], []),
        ([("IdentificationCode", "USA")], ["USA"]),
    ],
)
def test_places(places: list[tuple[str, str]], expected: list[str]) -> None:
    project = PROJECT + "".join(place(tag, code) for tag, code in places)

    assert parse_notice(xml(lot(project=project))).lots[0].countries == expected


def test_only_the_language_of_the_notice_is_read() -> None:
    project = "<Name languageID='FRA'>Pompes</Name><Name languageID='NLD'>Pompen</Name>"

    assert parse_notice(xml(project=project)).title == "Pompen"
    assert parse_notice(xml(project="<Name languageID='FRA'>Pompes</Name>")).title == "Pompes"


def test_segments_have_stable_ids() -> None:
    criterion = (
        "<SelectionCriteria><Name>Papers</Name><Description>VCA</Description></SelectionCriteria>"
    )
    lots = lot(
        project=f"{PROJECT}<Description>Twee pompen</Description>",
        terms=EXT.format(criterion + criterion.replace("VCA", "ISO")),
    )

    segments = {s.id: s.text for s in parse_notice(xml(lots)).all_segments()}

    assert segments == {
        "lot-1.title": "Pompen",
        "lot-1.description.1": "Twee pompen",
        "lot-1.selection-criteria.1": "Papers\nVCA",
        "lot-1.selection-criteria.2": "Papers\nISO",
    }


def test_contact_details_are_never_read() -> None:
    contact = "<Contact><Name>Anna Smit</Name><Telephone>0612345678</Telephone></Contact>"
    company = (
        f"<Organizations><Organization><Company>{contact}</Company></Organization></Organizations>"
    )

    assert "Anna" not in parse_notice(xml(extension=company)).model_dump_json()


@pytest.mark.parametrize(
    ("content", "message"),
    [
        (b"not xml", "not a safe, valid XML"),
        (b"", "not a safe, valid XML"),
        (b"<Other/>", "not a ContractNotice"),
        (b"<!DOCTYPE x [<!ENTITY a 'b'>]><ContractNotice>&a;</ContractNotice>", "not a safe"),
        (b"<!DOCTYPE x SYSTEM 'file:///etc/passwd'><ContractNotice/>", "not a safe"),
        (xml(lot("other")), "unexpected number"),
        (xml(lot(), lot()), "same number"),
        (xml(lot(process=deadline("TenderSubmissionDeadlinePeriod", "soon"))), "date is not valid"),
        (xml(project=PROJECT + amount("many")), "not a number"),
    ],
)
def test_a_bad_file_is_refused(content: bytes, message: str) -> None:
    with pytest.raises(NoticeError, match=message):
        parse_notice(content)
