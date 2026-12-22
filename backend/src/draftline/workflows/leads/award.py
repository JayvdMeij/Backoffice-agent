"""Read who won which part of a public contract (TED, eForms XML).

Only the paths listed here are read. Contact details and owners are not on the list.
"""

import re
from datetime import date
from xml.etree.ElementTree import Element

from draftline.core.llm.untrusted import without_invisible
from draftline.core.models import StrictModel
from draftline.ted import fixtures
from draftline.ted.xml import (
    COUNTRIES,
    EXT,
    NoticeError,
    Segment,
    Value,
    amount,
    child,
    countries,
    cpv_codes,
    elements,
    first,
    notice_url,
    read_date,
    read_root,
    required,
    segments,
    texts,
    values,
)
from draftline.workflows.leads.companies import Company, has_legal_form, registration

_ORGANIZATION = f"{EXT}/Organizations/Organization"
_COMPANY_ID = f"{_ORGANIZATION}/Company/PartyLegalEntity/CompanyID"
_RESULT = f"{EXT}/NoticeResult"
_PROJECT = (
    "Name",
    "Description",
    "Note",
    "MainCommodityClassification/ItemClassificationCode",
    "AdditionalCommodityClassification/ItemClassificationCode",
    "RealizedLocation/Address/Region",
    "RealizedLocation/Address/Country/IdentificationCode",
)
_PERIOD = ("PlannedPeriod/StartDate", "PlannedPeriod/EndDate")
READ_PATHS = frozenset(
    (
        f"{EXT}/Publication/NoticePublicationID",
        f"{EXT}/Publication/PublicationDate",
        "ContractFolderID",
        "NoticeLanguageCode",
        "ContractingParty/Party/PartyIdentification/ID",
        f"{_ORGANIZATION}/NaturalPersonIndicator",
        f"{_ORGANIZATION}/Company/PartyIdentification/ID",
        f"{_ORGANIZATION}/Company/PartyName/Name",
        f"{_ORGANIZATION}/Company/PostalAddress/Country/IdentificationCode",
        _COMPANY_ID,
        f"{_RESULT}/LotResult/TenderResultCode",
        f"{_RESULT}/LotResult/TenderLot/ID",
        f"{_RESULT}/LotResult/LotTender/ID",
        f"{_RESULT}/LotTender/ID",
        f"{_RESULT}/LotTender/LegalMonetaryTotal/PayableAmount",
        f"{_RESULT}/LotTender/TenderingParty/ID",
        f"{_RESULT}/TenderingParty/ID",
        f"{_RESULT}/TenderingParty/Tenderer/ID",
        *(f"ProcurementProject/{path}" for path in _PROJECT),
        "ProcurementProjectLot/ID",
        *(f"ProcurementProjectLot/ProcurementProject/{path}" for path in (*_PROJECT, *_PERIOD)),
    )
)
_MAX_NAME = 200


class Winner(Company):
    """A company that got the contract, or a part of it."""

    natural_person: bool = False


class AwardedLot(StrictModel):
    """One part of a contract, and who won it."""

    id: str
    title: str
    cpv: list[str]
    countries: list[str]
    winners: list[Winner]
    value: Value | None
    starts: date | None
    ends: date | None
    segments: list[Segment]


class Award(StrictModel):
    """A contract award notice, without personal contact details."""

    number: str
    procedure: str
    """The same for every notice about one contract."""
    published: date
    title: str
    buyers: list[Company]
    segments: list[Segment]
    lots: list[AwardedLot]

    @property
    def url(self) -> str:
        """Public page of the notice."""
        return notice_url(self.number)

    def lot(self, lot_id: str) -> AwardedLot:
        """Return one lot."""
        for lot in self.lots:
            if lot.id == lot_id:
                return lot
        raise NoticeError(f"the notice has no {lot_id}")


def parse_award(xml: bytes) -> Award:
    """Read a notice. Missing facts become None or an empty list, never a guess."""
    root = read_root(xml, "ContractAwardNotice")
    language = first(root, "NoticeLanguageCode") or ""
    project = child(root, "ProcurementProject")
    companies = _companies(root, language)
    results = _results(root, companies)
    number = required(root, f"{EXT}/Publication/NoticePublicationID").lstrip("0")
    lots = [
        _lot(element, project, results, language)
        for element in elements(root, "ProcurementProjectLot")
    ]
    if not lots:
        raise NoticeError("the notice has no lots")
    if len({lot.id for lot in lots}) != len(lots):
        raise NoticeError("the notice has two lots with the same number")
    buyers = [
        Company.model_validate(companies[party].model_dump(exclude={"natural_person"}))
        for party in values(root, "ContractingParty/Party/PartyIdentification/ID")
        if party in companies
    ]
    found = [
        *segments(project, "Description", "description", language),
        *segments(project, "Note", "note", language),
    ]
    return Award(
        number=number,
        procedure=first(root, "ContractFolderID") or number,
        published=read_date(required(root, f"{EXT}/Publication/PublicationDate")),
        title=" / ".join(texts(project, "Name", language)) or "(no title)",
        buyers=buyers,
        segments=[Segment(id=f"notice.{s.id}", text=s.text) for s in found],
        lots=lots,
    )


def _companies(root: Element, language: str) -> dict[str, Winner]:
    found = {}
    for element in elements(root, _ORGANIZATION):
        for company in elements(element, "Company"):
            code = first(company, "PostalAddress/Country/IdentificationCode")
            country = COUNTRIES.get(code, code) if code else None
            numbers = [
                number
                for text in values(company, "PartyLegalEntity/CompanyID")
                if (number := registration(text, country))
            ]
            names = texts(company, "PartyName/Name", language)
            if not names:
                continue
            found[required(company, "PartyIdentification/ID")] = Winner(
                name=clean_name(names[0]),
                country=country,
                registration=next(iter(numbers), None),
                natural_person=first(element, "NaturalPersonIndicator") == "true",
            )
    return found


def clean_name(name: str) -> str:
    """Make a name safe to show and to pass on: one line, no hidden characters, not endless."""
    return " ".join(without_invisible(name).split())[:_MAX_NAME]


def _results(
    root: Element, companies: dict[str, Winner]
) -> dict[str, tuple[list[Winner], Value | None]]:
    """Return the winners and the value for every lot that has a winner."""
    parties = {
        required(party, "ID"): [i for i in values(party, "Tenderer/ID") if i in companies]
        for party in elements(root, f"{_RESULT}/TenderingParty")
    }
    tenders = {required(tender, "ID"): tender for tender in elements(root, f"{_RESULT}/LotTender")}
    results: dict[str, tuple[list[Winner], Value | None]] = {}
    for result in elements(root, f"{_RESULT}/LotResult"):
        # Another code means that nobody won. "unpublished" can come with a winner.
        if first(result, "TenderResultCode") in ("clos-nw", "open-nw"):
            continue
        won = [tenders[i] for i in values(result, "LotTender/ID") if i in tenders]
        members = dict.fromkeys(
            member
            for tender in won
            for party in values(tender, "TenderingParty/ID")
            for member in parties.get(party, [])
        )
        amounts = [
            found
            for tender in won
            for element in elements(tender, "LegalMonetaryTotal/PayableAmount")
            if (found := amount(element))
        ]
        value = amounts[0] if len(won) == 1 and amounts else None
        for lot in values(result, "TenderLot/ID"):
            results[lot] = ([companies[member] for member in members], value)
    return results


def _lot(
    element: Element,
    notice_project: Element,
    results: dict[str, tuple[list[Winner], Value | None]],
    language: str,
) -> AwardedLot:
    raw = required(element, "ID")
    match = re.fullmatch(r"LOT-(\d+)", raw)
    if not match:
        raise NoticeError("a lot has an unexpected number")
    lot_id = f"lot-{int(match[1])}"
    project = child(element, "ProcurementProject")
    title = " / ".join(texts(project, "Name", language)) or "(no title)"
    winners, value = results.get(raw, ([], None))
    starts, ends = (first(project, path) for path in _PERIOD)
    found = [
        Segment(id="title", text=title),
        *segments(project, "Description", "description", language),
        *segments(project, "Note", "note", language),
    ]
    return AwardedLot(
        id=lot_id,
        title=title,
        cpv=cpv_codes(project),
        countries=countries(project) or countries(notice_project),
        winners=winners,
        value=value,
        starts=read_date(starts) if starts else None,
        ends=read_date(ends) if ends else None,
        segments=[Segment(id=f"{lot_id}.{s.id}", text=s.text) for s in found],
    )


def make_fixture(xml: bytes, number: str) -> bytes:
    """Make a small test file without contact details."""
    return fixtures.reduce_notice(xml, number, keep=READ_PATHS, parse=parse_award, clean=_clean)


def _clean(path: str, text: str) -> str:
    """Keep only a real registration number. The field sometimes holds a phone number."""
    if path != _COMPANY_ID:
        return text
    found = (registration(text, country) for country in ("BE", "DE", "NL"))
    return next((number.split(":")[1] for number in found if number), "removed")


def possible_names(fixture: bytes) -> list[str]:
    """List text that may hold a name, and every winner without a legal form."""
    award = parse_award(fixture)
    text = [*award.segments, *(segment for lot in award.lots for segment in lot.segments)]
    winners = {winner.name for lot in award.lots for winner in lot.winners}
    return [
        *fixtures.possible_names(text),
        *(f"winner: {name}" for name in sorted(winners) if not has_legal_form(name)),
    ]
