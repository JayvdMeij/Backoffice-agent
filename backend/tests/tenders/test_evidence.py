from decimal import Decimal

import pytest

from draftline.workflows.tenders.evidence import locate, locate_all, mentions_amount
from draftline.workflows.tenders.schemas import SourceRef

TEXTS = {"notice.description.1": "Onderhoud van\n pompen", "lot-1.title": "Gemalen"}


def ref(segment: str, quote: str) -> SourceRef:
    return SourceRef(segment_id=segment, quote=quote)


@pytest.mark.parametrize(
    ("segment", "quote", "found"),
    [
        ("lot-1.title", "Gemalen", "lot-1.title"),
        ("description.1", "van pompen", "notice.description.1"),
        ("lot-1.title", "Onderhoud", "notice.description.1"),
        ("lot-1.title", "gemalen", None),
        ("lot-1.title", " ", None),
    ],
)
def test_locate(segment: str, quote: str, found: str | None) -> None:
    located = locate(ref(segment, quote), TEXTS)

    assert (located and located.segment_id) == found


def test_one_invented_quote_spoils_the_evidence() -> None:
    good, bad = ref("lot-1.title", "Gemalen"), ref("lot-1.title", "Treinen")

    assert locate_all([good], TEXTS) == [good]
    assert locate_all([], TEXTS) == []
    assert locate_all([good, bad], TEXTS) is None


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
