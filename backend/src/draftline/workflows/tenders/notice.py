"""Read a TED notice (eForms XML) into fixed fields and numbered pieces of text.

Only the paths listed here are read. Contact details, owners and internal references
are not on the list, so they never enter the system.
"""

import re
from collections.abc import Iterator
from datetime import date
from decimal import Decimal, InvalidOperation
from xml.etree.ElementTree import Element, ParseError

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring

from draftline.core.models import StrictModel

_EXT = "UBLExtensions/UBLExtension/ExtensionContent/EformsExtension"
_ORGANIZATION = f"{_EXT}/Organizations/Organization/Company"
_QUALIFICATION = (
    "TenderingTerms/TendererQualificationRequest/SpecificTendererRequirement/Description"
)
_CRITERIA = f"TenderingTerms/{_EXT}/SelectionCriteria"

# Paths inside ProcurementProject, both for the whole notice and for a lot.
_PROJECT = (
    "Name",
    "Description",
    "Note",
    "RequestedTenderTotal/EstimatedOverallContractAmount",
    f"RequestedTenderTotal/{_EXT}/FrameworkMaximumAmount",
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
        f"{_EXT}/Publication/NoticePublicationID",
        f"{_EXT}/Publication/PublicationDate",
        f"{_EXT}/Changes/ChangeReason/ReasonDescription",
        "NoticeLanguageCode",
        "ContractingParty/Party/PartyIdentification/ID",
        f"{_ORGANIZATION}/PartyIdentification/ID",
        f"{_ORGANIZATION}/PartyName/Name",
        _QUALIFICATION,
        *(f"ProcurementProject/{path}" for path in _PROJECT),
        *(f"ProcurementProjectLot/{path}" for path in _LOT),
    )
)

_COUNTRIES = {
    "AUT": "AT", "BEL": "BE", "BGR": "BG", "CHE": "CH", "CYP": "CY", "CZE": "CZ", "DEU": "DE",
    "DNK": "DK", "EST": "EE", "ESP": "ES", "FIN": "FI", "FRA": "FR", "GBR": "GB", "GRC": "GR",
    "HRV": "HR", "HUN": "HU", "IRL": "IE", "ISL": "IS", "ITA": "IT", "LIE": "LI", "LTU": "LT",
    "LUX": "LU", "LVA": "LV", "MLT": "MT", "NLD": "NL", "NOR": "NO", "POL": "PL", "PRT": "PT",
    "ROU": "RO", "SWE": "SE", "SVN": "SI", "SVK": "SK",
}  # fmt: skip


# A region code can stand next to a country ("anyw-cou": anywhere in that country, which
# adds nothing) or instead of one ("anyw", "anyw-eea": anywhere, or anywhere in the EEA).
_ANYWHERE_IN_COUNTRY = "anyw-cou"

# Buyers who do not want to give a value fill in 0 or 1.
_LARGEST_PLACEHOLDER = 1


class NoticeError(ValueError):
    """The file is not a contract notice we can read."""


class Segment(StrictModel):
    """A piece of the notice that a claim can point to."""

    id: str
    text: str


class Value(StrictModel):
    """An amount of money."""

    amount: Decimal
    currency: str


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
        return f"https://ted.europa.eu/en/notice/-/detail/{self.number}"

    def all_segments(self) -> list[Segment]:
        """Every piece of text, first of the notice and then of each lot."""
        return [*self.segments, *(segment for lot in self.lots for segment in lot.segments)]


def parse_notice(xml: bytes) -> Notice:
    """Read a notice. Missing facts become None or an empty list, never a guess."""
    try:
        root = fromstring(xml, forbid_dtd=True)
    except (ParseError, DefusedXmlException) as error:
        raise NoticeError(f"not a safe, valid XML file: {type(error).__name__}") from None
    if _local(root) != "ContractNotice":
        raise NoticeError(f"not a contract notice: {_local(root)}")
    language = _first(root, "NoticeLanguageCode") or ""
    project = _child(root, "ProcurementProject")
    lots = [
        _lot(element, project, language) for element in _elements(root, "ProcurementProjectLot")
    ]
    if not lots:
        raise NoticeError("the notice has no lots")
    if len({lot.id for lot in lots}) != len(lots):
        raise NoticeError("the notice has two lots with the same number")
    segments = [
        *_segments(root, f"{_EXT}/Changes/ChangeReason/ReasonDescription", "correction", language),
        *_segments(project, "Description", "description", language),
        *_segments(project, "Note", "note", language),
        *_segments(project, "RealizedLocation/Description", "place", language),
        *_segments(root, _QUALIFICATION, "exclusion-grounds", language),
    ]
    title = " / ".join(_texts(project, "Name", language))
    return Notice(
        number=_required(root, f"{_EXT}/Publication/NoticePublicationID").lstrip("0"),
        published=_date(_required(root, f"{_EXT}/Publication/PublicationDate")),
        title=title or "(no title)",
        buyer=_buyer(root, language),
        cpv=_cpv(project),
        value=_value(project),
        segments=[Segment(id=f"notice.{s.id}", text=s.text) for s in segments],
        lots=lots,
    )


def _lot(element: Element, notice_project: Element, language: str) -> Lot:
    match = re.fullmatch(r"LOT-(\d+)", _required(element, "ID"))
    if not match:
        raise NoticeError("a lot has an unexpected number")
    lot_id = f"lot-{int(match[1])}"
    project = _child(element, "ProcurementProject")
    title = " / ".join(_texts(project, "Name", language)) or "(no title)"
    segments = [
        Segment(id="title", text=title),
        *_segments(project, "Description", "description", language),
        *_segments(project, "Note", "note", language),
        *_segments(project, "RealizedLocation/Description", "place", language),
        *_criteria(element, language),
        *_segments(element, _QUALIFICATION, "qualification", language),
        *_segments(
            element,
            "TenderingTerms/ContractExecutionRequirement/Description",
            "conditions",
            language,
        ),
    ]
    deadlines = [_date(text) for path in _DEADLINES for text in _values(element, path)]
    return Lot(
        id=lot_id,
        title=title,
        cpv=_cpv(project),
        countries=_countries(project) or _countries(notice_project),
        deadline=min(deadlines, default=None),
        value=_value(project),
        languages=sorted(set(_values(element, "TenderingTerms/Language/ID"))),
        segments=[Segment(id=f"{lot_id}.{s.id}", text=s.text) for s in segments],
    )


def _criteria(lot: Element, language: str) -> Iterator[Segment]:
    """Keep the name and the description of a selection criterion together."""
    number = 0
    for criterion in _elements(lot, _CRITERIA):
        parts = [*_texts(criterion, "Name", language), *_texts(criterion, "Description", language)]
        if parts:
            number += 1
            yield Segment(id=f"selection-criteria.{number}", text="\n".join(parts))


def _segments(parent: Element, path: str, name: str, language: str) -> list[Segment]:
    texts = list(dict.fromkeys(_texts(parent, path, language)))
    return [Segment(id=f"{name}.{number}", text=text) for number, text in enumerate(texts, 1)]


def _buyer(root: Element, language: str) -> str:
    buyers = set(_values(root, "ContractingParty/Party/PartyIdentification/ID"))
    names = [
        name
        for company in _elements(root, _ORGANIZATION)
        if buyers.intersection(_values(company, "PartyIdentification/ID"))
        for name in _texts(company, "PartyName/Name", language)
    ]
    return " / ".join(dict.fromkeys(names)) or "(unknown buyer)"


def _cpv(project: Element) -> list[str]:
    main = _values(project, "MainCommodityClassification/ItemClassificationCode")
    extra = _values(project, "AdditionalCommodityClassification/ItemClassificationCode")
    return list(dict.fromkeys([*main, *extra]))


def _countries(project: Element) -> list[str]:
    codes = [
        *_values(project, "RealizedLocation/Address/Country/IdentificationCode"),
        *_values(project, "RealizedLocation/Address/Region"),
    ]
    return sorted({_COUNTRIES.get(code, code) for code in codes} - {_ANYWHERE_IN_COUNTRY})


def _value(project: Element) -> Value | None:
    """Return the estimated value, or else the maximum of the framework, if it is a real one."""
    for path in (
        "RequestedTenderTotal/EstimatedOverallContractAmount",
        f"RequestedTenderTotal/{_EXT}/FrameworkMaximumAmount",
    ):
        for element in _elements(project, path):
            try:
                amount = Decimal((element.text or "").strip())
            except InvalidOperation:
                raise NoticeError("an amount is not a number") from None
            if amount > _LARGEST_PLACEHOLDER:
                whole = amount.quantize(Decimal(1))  # 200000.00 and 200000 are the same value.
                return Value(
                    amount=whole if whole == amount else amount,
                    currency=element.get("currencyID", "unknown"),
                )
    return None


def _date(text: str) -> date:
    """Read a date such as 2027-01-04+01:00. The time zone does not change the day."""
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        raise NoticeError("a date is not valid") from None


def _texts(parent: Element, path: str, language: str) -> list[str]:
    """Return texts in the language of the notice, or in every language when it has none."""
    elements = [element for element in _elements(parent, path) if (element.text or "").strip()]
    own = [element for element in elements if element.get("languageID") == language]
    return [tidy(element.text) for element in own or elements]


def tidy(text: str | None) -> str:
    """Remove spaces around the text and at the end of every line.

    Git hooks do the same to a saved notice. Without this the saved copy would lead to
    another question for the agent than the original, and mock mode would find no answer.
    """
    return re.sub(r"[ \t\r\f\v]+\n", "\n", (text or "").strip())


def _values(parent: Element, path: str) -> list[str]:
    return [text for e in _elements(parent, path) if (text := (e.text or "").strip())]


def _first(parent: Element, path: str) -> str | None:
    return next(iter(_values(parent, path)), None)


def _required(parent: Element, path: str) -> str:
    text = _first(parent, path)
    if text is None:
        raise NoticeError(f"the notice has no {path.rsplit('/', 1)[-1]}")
    return text


def _child(parent: Element, name: str) -> Element:
    child = parent.find(f"{{*}}{name}")
    if child is None:
        raise NoticeError(f"the notice has no {name}")
    return child


def _elements(parent: Element, path: str) -> list[Element]:
    return parent.findall("/".join(f"{{*}}{part}" for part in path.split("/")))


def _local(element: Element) -> str:
    return element.tag.rsplit("}", 1)[-1]
