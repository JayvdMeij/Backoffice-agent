"""Check what the agent says against the text of the notice, in plain code."""

import re
from collections.abc import Iterable, Mapping
from decimal import Decimal

from draftline.workflows.tenders.schemas import SourceRef

_NUMBER = re.compile(r"\d+(?:[.,' \u00a0]\d+)*")
_FACTORS = (
    (re.compile(r"\s*(?:miljoen|mln|mio|millionen|million|millions)\b", re.I), Decimal(1_000_000)),
    (re.compile(r"\s*(?:duizend|tausend|tsd|thousand|mille|k)\b", re.I), Decimal(1_000)),
)


def locate(ref: SourceRef, texts: Mapping[str, str]) -> SourceRef | None:
    """Find a quote in the notice, without looking at line breaks and repeated spaces.

    A literal quote with a wrong segment id is still evidence, so the id is corrected.
    A quote that is nowhere in the notice is not.
    """
    quote = _plain(ref.quote)
    if not quote:
        return None
    if quote in _plain(texts.get(ref.segment_id, "")):
        return ref
    for segment_id, text in texts.items():
        if quote in _plain(text):
            return ref.model_copy(update={"segment_id": segment_id})
    return None


def locate_all(refs: Iterable[SourceRef], texts: Mapping[str, str]) -> list[SourceRef] | None:
    """Find every quote, or return None when one of them is not in the notice."""
    found = [locate(ref, texts) for ref in refs]
    known = [ref for ref in found if ref is not None]
    return known if len(known) == len(found) else None


def mentions_amount(quote: str, amount: Decimal) -> bool:
    """Tell whether an amount is written in a quote, such as 1.200.000,- or 1,2 Mio."""
    for match in _NUMBER.finditer(quote):
        rest = quote[match.end() :]
        factor = next((f for pattern, f in _FACTORS if pattern.match(rest)), Decimal(1))
        if any(number * factor == amount for number in _readings(match[0])):
            return True
    return False


def _readings(text: str) -> set[Decimal]:
    """Read a number in every way it can be meant: 1.200 is 1200 or 1.2."""
    digits = re.sub(r"\D", "", text)
    readings = {Decimal(digits)}
    whole, separator, decimals = re.sub(r"[' \u00a0]", "", text).rpartition(
        "," if text.rfind(",") > text.rfind(".") else "."
    )
    if separator:
        readings.add(Decimal(f"{re.sub(r'\D', '', whole)}.{decimals}"))
    return readings


def _plain(text: str) -> str:
    return " ".join(text.split())
