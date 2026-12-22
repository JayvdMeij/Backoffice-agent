"""Read a TED notice (eForms XML) into fixed fields and numbered pieces of text.

Only the paths listed here are read. Contact details, owners and internal references
are not on the list, so they never enter the system.
"""

import re
from collections.abc import Iterator
from datetime import date
from xml.etree.ElementTree import Element

from draftline.core.models import StrictModel
from draftline.ted.xml import (
    EXT,
    ORGANIZATION,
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

_QUALIFICATION = (
    "TenderingTerms/TendererQualificationRequest/SpecificTendererRequirement/Description"
)
_CRITERIA = f"TenderingTerms/{EXT}/SelectionCriteria"

# Paths inside ProcurementProject, both for the whole notice and for a lot.
_PROJECT = (
    "Name",
    "Description",
    "Note",
    "RequestedTenderTotal/EstimatedOverallContractAmount",
    f"RequestedTenderTotal/{EXT}/FrameworkMaximumAmount",
    "MainCommodityClassification/ItemClassificationCode",
    "AdditionalCommodityClassification/ItemClassificationCode",
    "RealizedLocation/Description",
    "RealizedLocation/Address/Region",
    "RealizedLocation/Address/Country/IdentificationCode",
)
# A two-step procedure starts with a request to participate, so that date comes first.
_DEADLINES = (
    "TenderingProcess/ParticipationRequestReceptionPeriod/EndDate",
    "TenderingProcess/TenderSubmissionDeadlinePeriod/EndDate",
)
_LOT = (
    "ID",
    *(f"ProcurementProject/{path}" for path in _PROJECT),
    f"{_CRITERIA}/Name",
    f"{_CRITERIA}/Description",
    _QUALIFICATION,
    "TenderingTerms/ContractExecutionRequirement/Description",
    "TenderingTerms/Language/ID",
    *_DEADLINES,
)
READ_PATHS = frozenset(
    (
        f"{EXT}/Publication/NoticePublicationID",
        f"{EXT}/Publication/PublicationDate",
        f"{EXT}/Changes/ChangeReason/ReasonDescription",
        "NoticeLanguageCode",
        "ContractingParty/Party/PartyIdentification/ID",
        f"{ORGANIZATION}/PartyIdentification/ID",
        f"{ORGANIZATION}/PartyName/Name",
        _QUALIFICATION,
        *(f"ProcurementProject/{path}" for path in _PROJECT),
        *(f"ProcurementProjectLot/{path}" for path in _LOT),
    )
)


class Lot(StrictModel):
    """One part of a tender that can be won separately."""

    id: str
    title: str
    cpv: list[str]
    countries: list[str]
    deadline: date | None
    value: Value | None
    languages: list[str]
    segments: list[Segment]


class Notice(StrictModel):
    """A contract notice, without personal contact details."""

    number: str
    published: date
    title: str
    buyer: str
    cpv: list[str]
    value: Value | None
    segments: list[Segment]
    lots: list[Lot]

    @property
    def url(self) -> str:
        """Public page of the notice."""
        return notice_url(self.number)

    def all_segments(self) -> list[Segment]:
        """Every piece of text, first of the notice and then of each lot."""
        return [*self.segments, *(segment for lot in self.lots for segment in lot.segments)]


def parse_notice(xml: bytes) -> Notice:
    """Read a notice. Missing facts become None or an empty list, never a guess."""
    root = read_root(xml, "ContractNotice")
    language = first(root, "NoticeLanguageCode") or ""
    project = child(root, "ProcurementProject")
    lots = [_lot(element, project, language) for element in elements(root, "ProcurementProjectLot")]
    if not lots:
        raise NoticeError("the notice has no lots")
    if len({lot.id for lot in lots}) != len(lots):
        raise NoticeError("the notice has two lots with the same number")
    found = [
        *segments(root, f"{EXT}/Changes/ChangeReason/ReasonDescription", "correction", language),
        *segments(project, "Description", "description", language),
        *segments(project, "Note", "note", language),
        *segments(project, "RealizedLocation/Description", "place", language),
        *segments(root, _QUALIFICATION, "exclusion-grounds", language),
    ]
    title = " / ".join(texts(project, "Name", language))
    return Notice(
        number=required(root, f"{EXT}/Publication/NoticePublicationID").lstrip("0"),
        published=read_date(required(root, f"{EXT}/Publication/PublicationDate")),
        title=title or "(no title)",
        buyer=_buyer(root, language),
        cpv=cpv_codes(project),
        value=_value(project),
        segments=[Segment(id=f"notice.{s.id}", text=s.text) for s in found],
        lots=lots,
    )


def _lot(element: Element, notice_project: Element, language: str) -> Lot:
    match = re.fullmatch(r"LOT-(\d+)", required(element, "ID"))
    if not match:
        raise NoticeError("a lot has an unexpected number")
    lot_id = f"lot-{int(match[1])}"
    project = child(element, "ProcurementProject")
    title = " / ".join(texts(project, "Name", language)) or "(no title)"
    found = [
        Segment(id="title", text=title),
        *segments(project, "Description", "description", language),
        *segments(project, "Note", "note", language),
        *segments(project, "RealizedLocation/Description", "place", language),
        *_criteria(element, language),
        *segments(element, _QUALIFICATION, "qualification", language),
        *segments(
            element,
            "TenderingTerms/ContractExecutionRequirement/Description",
            "conditions",
            language,
        ),
    ]
    deadlines = [read_date(text) for path in _DEADLINES for text in values(element, path)]
    return Lot(
        id=lot_id,
        title=title,
        cpv=cpv_codes(project),
        countries=countries(project) or countries(notice_project),
        deadline=min(deadlines, default=None),
        value=_value(project),
        languages=sorted(set(values(element, "TenderingTerms/Language/ID"))),
        segments=[Segment(id=f"{lot_id}.{s.id}", text=s.text) for s in found],
    )


def _criteria(lot: Element, language: str) -> Iterator[Segment]:
    """Keep the name and the description of a selection criterion together."""
    number = 0
    for criterion in elements(lot, _CRITERIA):
        parts = [*texts(criterion, "Name", language), *texts(criterion, "Description", language)]
        if parts:
            number += 1
            yield Segment(id=f"selection-criteria.{number}", text="\n".join(parts))


def _value(project: Element) -> Value | None:
    """Return the estimated value, or else the maximum of the framework, if it is a real one."""
    for path in (
        "RequestedTenderTotal/EstimatedOverallContractAmount",
        f"RequestedTenderTotal/{EXT}/FrameworkMaximumAmount",
    ):
        for element in elements(project, path):
            if found := amount(element):
                return found
    return None


def _buyer(root: Element, language: str) -> str:
    buyers = set(values(root, "ContractingParty/Party/PartyIdentification/ID"))
    names = [
        name
        for company in elements(root, ORGANIZATION)
        if buyers.intersection(values(company, "PartyIdentification/ID"))
        for name in texts(company, "PartyName/Name", language)
    ]
    return " / ".join(dict.fromkeys(names)) or "(unknown buyer)"
