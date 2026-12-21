import pytest
from pydantic import JsonValue

from draftline.core.redaction import redact, redact_text


@pytest.mark.parametrize(
    "phone",
    [
        "+31 6 12345678",
        "+31612345678",
        "0031 20 123 45 67",
        "06-12345678",
        "020 123 4567",
        "(020) 123 45 67",
        "+32 (0)3 450 45 11",
        "+49 30 1234567",
        "03/450.45.11",
    ],
)
def test_phone_numbers_are_removed(phone: str) -> None:
    assert redact_text(f"Call {phone} today") == "Call [phone] today"


@pytest.mark.parametrize(
    "text",
    [
        "886473-2026",
        "2027-01-04",
        "2026-12-21T10:00:00",
        "42122220",
        "€ 2.500.000,00",
        "0.05",
        "EUR 0",
        "VCA**",
        "ISO 9001",
        "lot-1.selection-criteria.2",
        "NL123456789B01",
    ],
)
def test_business_data_is_left_alone(text: str) -> None:
    assert redact_text(text) == text


def test_nested_data_is_redacted_including_keys() -> None:
    data: JsonValue = {"a@b.nl": ["mail c.d+e@f-g.co.uk", 1, None], "x": {"y": True}}

    assert redact(data) == {"[email]": ["mail [email]", 1, None], "x": {"y": True}}


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("NL91 ABNA 0417 1643 00", "[iban]"),
        ("Pay NL91ABNA0417164300 now", "Pay [iban] now"),
        ("NL91 ABNA 0417 1643 00 EUR 500", "[iban] EUR 500"),
        ("DE89370400440532013000.", "[iban]."),
        ("BE68 5390 0754 7034, BIC", "[iban], BIC"),
        ("NL92 ABNA 0417 1643 00 is wrong", "NL92 ABNA [phone] is wrong"),
    ],
)
def test_bank_accounts_are_removed(text: str, expected: str) -> None:
    assert redact_text(text) == expected
