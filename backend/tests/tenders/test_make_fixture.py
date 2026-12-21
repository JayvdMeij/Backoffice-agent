"""A saved copy of a notice must read the same as the original, without contact details."""

from pathlib import Path

from draftline.workflows.tenders.fixtures import make_fixture, possible_names
from draftline.workflows.tenders.notice import parse_notice

NOTICE = Path(__file__).parents[3] / "fixtures" / "ted" / "762807-2026.xml"
TITLE = "Preventief en correctief onderhoud rioolgemalen"


def original(text: str) -> bytes:
    xml = NOTICE.read_text(encoding="utf-8")
    assert TITLE in xml
    return xml.replace(TITLE, f"{TITLE} {text}").encode()


def test_contact_details_are_removed() -> None:
    fixture = make_fixture(original("bel 030 123 45 67 of a@example.com"), "762807-2026")

    assert b"[phone] of [email]" in fixture
    assert b"example.com" not in fixture


def test_the_copy_survives_a_hook_that_trims_lines() -> None:
    notice = original("met spaties  \n  en een tweede regel")
    fixture = make_fixture(notice, "762807-2026")
    trimmed = b"\n".join(line.rstrip() for line in fixture.split(b"\n"))

    assert fixture == trimmed
    assert parse_notice(fixture) == parse_notice(notice)


def test_text_that_may_be_a_name_is_listed() -> None:
    [first, *_] = possible_names(make_fixture(original("vraag dhr. Jansen"), "762807-2026"))

    assert first.endswith("dhr. Jansen")
