"""Recognise an amount in the text of a notice, in plain code."""

import re
from decimal import Decimal

_NUMBER = re.compile(r"\d+(?:[.,' \u00a0]\d+)*")
_FACTORS = (
    (re.compile(r"\s*(?:miljoen|mln|mio|millionen|million|millions)\b", re.I), Decimal(1_000_000)),
    (re.compile(r"\s*(?:duizend|tausend|tsd|thousand|mille|k)\b", re.I), Decimal(1_000)),
)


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
