from decimal import Decimal

import pytest

from draftline.ted.evidence import mentions_amount


@pytest.mark.parametrize(
    ("quote", "amount"),
    [
        ("€ 1.200.000", 1_200_000),
        ("€1.095.000,00", 1_095_000),
        ("€ 325.000,-.", 325_000),
        ("EUR 1,200,000.50", "1200000.50"),
        ("1 200 000 euro", 1_200_000),
        ("11 miljoen", 11_000_000),
        ("1,2 Mio. EUR", 1_200_000),
        ("0.75 million", 750_000),
        ("300 duizend", 300_000),
        ("EUR 45000000", 45_000_000),
        ("4 jaar, circa € 300.000 per jaar", 300_000),
    ],
)
def test_an_amount_is_recognised(quote: str, amount: int | str) -> None:
    assert mentions_amount(quote, Decimal(amount))


@pytest.mark.parametrize(
    ("quote", "amount"),
    [
        ("€ 1.200.000", 120_000),
        ("€ 45.000.000", 900_000),
        ("11 miljoen", 11),
        ("no amount", 1),
        ("300.000 per jaar, 4 jaar", 1_200_000),
    ],
)
def test_another_amount_is_not(quote: str, amount: int) -> None:
    assert not mentions_amount(quote, Decimal(amount))
