"""Read the XML of a TED notice (eForms), safely and without guessing."""

import re
from datetime import date
from decimal import Decimal, InvalidOperation
from xml.etree.ElementTree import Element, ParseError

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import fromstring

from draftline.core.models import StrictModel

EXT = "UBLExtensions/UBLExtension/ExtensionContent/EformsExtension"
ORGANIZATION = f"{EXT}/Organizations/Organization/Company"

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
    """The file is not a notice we can read."""


class Segment(StrictModel):
    """A piece of the notice that a claim can point to."""

    id: str
    text: str


class Value(StrictModel):
    """An amount of money."""

    amount: Decimal
    currency: str


def notice_url(number: str) -> str:
    """Public page of a notice."""
    return f"https://ted.europa.eu/en/notice/-/detail/{number}"


def read_root(xml: bytes, kind: str) -> Element:
    """Parse a notice of one kind, such as ContractNotice."""
    try:
        root: Element = fromstring(xml, forbid_dtd=True)
    except (ParseError, DefusedXmlException) as error:
        raise NoticeError(f"not a safe, valid XML file: {type(error).__name__}") from None
    if local_name(root) != kind:
        raise NoticeError(f"not a {kind}: {local_name(root)}")
    return root


def amount(element: Element) -> Value | None:
    """Read an amount of money. A placeholder is no amount."""
    try:
        number = Decimal((element.text or "").strip())
    except InvalidOperation:
        raise NoticeError("an amount is not a number") from None
    if number <= _LARGEST_PLACEHOLDER:
        return None
    whole = number.quantize(Decimal(1))  # 200000.00 and 200000 are the same value.
    return Value(
        amount=whole if whole == number else number,
        currency=element.get("currencyID", "unknown"),
    )


def segments(parent: Element, path: str, name: str, language: str) -> list[Segment]:
    """Number the texts at a path, so a claim can point to one of them."""
    unique = dict.fromkeys(texts(parent, path, language))
    return [Segment(id=f"{name}.{number}", text=text) for number, text in enumerate(unique, 1)]


def cpv_codes(project: Element) -> list[str]:
    """Return the codes for the kind of work, the main one first."""
    main = values(project, "MainCommodityClassification/ItemClassificationCode")
    extra = values(project, "AdditionalCommodityClassification/ItemClassificationCode")
    return list(dict.fromkeys([*main, *extra]))


def countries(project: Element) -> list[str]:
    """Return the countries where the work is, or a region code we do not know."""
    codes = [
        *values(project, "RealizedLocation/Address/Country/IdentificationCode"),
        *values(project, "RealizedLocation/Address/Region"),
    ]
    return sorted({_COUNTRIES.get(code, code) for code in codes} - {_ANYWHERE_IN_COUNTRY})


def read_date(text: str) -> date:
    """Read a date such as 2027-01-04+01:00. The time zone does not change the day."""
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        raise NoticeError("a date is not valid") from None


def texts(parent: Element, path: str, language: str) -> list[str]:
    """Return texts in the language of the notice, or in every language when it has none."""
    filled = [element for element in elements(parent, path) if (element.text or "").strip()]
    own = [element for element in filled if element.get("languageID") == language]
    return [tidy(element.text) for element in own or filled]


def tidy(text: str | None) -> str:
    """Remove spaces around the text and at the end of every line.

    Git hooks do the same to a saved notice. Without this the saved copy would lead to
    another question for the agent than the original, and mock mode would find no answer.
    """
    return re.sub(r"[ \t\r\f\v]+\n", "\n", (text or "").strip())


def values(parent: Element, path: str) -> list[str]:
    """Return every text at a path that is not empty."""
    return [text for e in elements(parent, path) if (text := (e.text or "").strip())]


def first(parent: Element, path: str) -> str | None:
    """Return the first text at a path."""
    return next(iter(values(parent, path)), None)


def required(parent: Element, path: str) -> str:
    """Return the first text at a path, or fail."""
    text = first(parent, path)
    if text is None:
        raise NoticeError(f"the notice has no {path.rsplit('/', 1)[-1]}")
    return text


def child(parent: Element, name: str) -> Element:
    """Return an element that must be there."""
    found = parent.find(f"{{*}}{name}")
    if found is None:
        raise NoticeError(f"the notice has no {name}")
    return found


def elements(parent: Element, path: str) -> list[Element]:
    """Find elements by path, in any namespace."""
    return parent.findall("/".join(f"{{*}}{part}" for part in path.split("/")))


def local_name(element: Element) -> str:
    """Return the name without its namespace."""
    return element.tag.rsplit("}", 1)[-1]
