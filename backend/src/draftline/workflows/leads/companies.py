"""Recognise a company by its number or its name.

TED does not check what buyers fill in. In the notices we looked at, the field for the
registration number also held phone numbers, tax numbers of another kind and made-up codes.
So a number only counts when it has the right form and, where there is one, check digit.
"""

import re

from draftline.core.models import StrictModel

_BELGIAN = re.compile(r"(?<!\d)([01]\d{3})[. ]?(\d{3})[. ]?(\d{3})(?!\d)")
_GERMAN = re.compile(r"(?<!\d)(\d{3}) ?(\d{3}) ?(\d{3})(?!\d)|(?<!\d)(\d{3}(?: ?\d{2}){3})(?!\d)")
_DUTCH = re.compile(r"\s*(?:kvk\D{0,10})?(\d{8})\s*", re.IGNORECASE)

_FORMS = {
    "bv", "nv", "vof", "bvba", "srl", "sprl", "sa", "cv", "cvba", "vzw", "asbl", "gmbh", "mbh",
    "ag", "kg", "kgaa", "ohg", "ug", "se", "ev", "eg", "sarl", "sas", "ltd", "plc", "spa",
}  # fmt: skip
_JOINED = {"b v": "bv", "n v": "nv", "v o f": "vof", "v z w": "vzw", "s a": "sa", "e v": "ev"}


class Company(StrictModel):
    """An organisation, without contact details."""

    name: str
    country: str | None = None
    registration: str | None = None
    """A checked number, such as ``NL:20052878``. None when the source has no valid one."""

    @property
    def key(self) -> str:
        """Always the same for the same company, as far as the source lets us tell."""
        return self.registration or f"name:{self.country or '??'}:{plain_name(self.name)}"


def registration(text: str, country: str | None) -> str | None:
    """Return a checked registration or VAT number, or None. Never a guess."""
    if country == "NL" and (match := _DUTCH.fullmatch(text)):
        return f"NL:{match[1]}"  # The Dutch number has no check digit.
    if country == "BE":
        for match in _BELGIAN.finditer(text):
            digits = "".join(match.groups())
            if 97 - int(digits[:8]) % 97 == int(digits[8:]):
                return f"BE:{digits}"
    if country == "DE":
        for match in _GERMAN.finditer(text):
            digits = re.sub(r"\D", "", match[0])
            if _is_german_vat(digits):
                return f"DE:{digits}"
    return None


def _is_german_vat(digits: str) -> bool:
    product = 10
    for digit in digits[:8]:
        total = (int(digit) + product) % 10 or 10
        product = total * 2 % 11
    return (11 - product) % 10 == int(digits[8])


def plain_name(name: str) -> str:
    """Write a name in one way: ``Kanters B.V.`` and ``KANTERS BV`` are the same."""
    words = f" {' '.join(re.sub(r'[^\w]+', ' ', name.casefold()).split())} "
    for spelled, joined in _JOINED.items():
        words = words.replace(f" {spelled} ", f" {joined} ")
    return words.strip()


def has_legal_form(name: str) -> bool:
    """Tell whether a name says what kind of company it is. Without it, it may be a person."""
    return not _FORMS.isdisjoint(plain_name(name).split())


def without_legal_form(name: str) -> str:
    """Return the plain name without words such as BV and GmbH."""
    return " ".join(word for word in plain_name(name).split() if word not in _FORMS)


def same_name(one: str, other: str) -> bool:
    """Compare names. One that leaves out the legal form also counts as the same."""
    if plain_name(one) == plain_name(other):
        return True
    if has_legal_form(one) and has_legal_form(other):
        return False
    base = without_legal_form(one)
    return bool(base) and base == without_legal_form(other)
