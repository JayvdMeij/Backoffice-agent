"""Small notices for tests, so each test shows only what matters."""

from datetime import date
from decimal import Decimal
from pathlib import Path

from draftline.core.company_profile import load_company_profile
from draftline.ted.xml import Segment, Value
from draftline.workflows.tenders.notice import Lot, Notice

PROFILE = load_company_profile(Path(__file__).parents[3] / "fixtures" / "company_profile.yaml")
AS_OF = date(2026, 12, 21)


def euro(amount: int, currency: str = "EUR") -> Value:
    return Value(amount=Decimal(amount), currency=currency)


def lot(**changes: object) -> Lot:
    data = {
        "id": "lot-1",
        "title": "Pumps",
        "cpv": ["42122220"],
        "countries": ["NL"],
        "deadline": date(2027, 2, 1),
        "value": euro(200_000),
        "languages": ["NLD"],
        "segments": [Segment(id="lot-1.title", text="Pumps")],
    }
    return Lot.model_validate(data | changes)


def notice(*lots: Lot, **changes: object) -> Notice:
    data = {
        "number": "1-2026",
        "published": AS_OF,
        "title": "Pumps",
        "buyer": "Water Authority",
        "cpv": ["42122220"],
        "value": None,
        "segments": [],
        "lots": list(lots or (lot(),)),
    }
    return Notice.model_validate(data | changes)
