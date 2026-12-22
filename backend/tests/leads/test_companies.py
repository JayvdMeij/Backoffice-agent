import pytest

from draftline.workflows.leads.companies import Company, has_legal_form, registration, same_name


@pytest.mark.parametrize(
    ("text", "country", "expected"),
    [
        ("20052878", "NL", "NL:20052878"),
        ("KvK 20052878", "NL", "NL:20052878"),
        ("BE 0425.250.770", "BE", "BE:0425250770"),
        ("0442770356_d02830a0-3263-44bd-9104", "BE", "BE:0442770356"),
        ("DE815503560", "DE", "DE:815503560"),
        ("DE 813 53 95 84", "DE", "DE:813539584"),
        # The same company, written in two ways by two buyers.
        ("128244365", "DE", "DE:128244365"),
        ("Ust-ID-Nr.128244365", "DE", "DE:128244365"),
        # All of these are in real notices.
        ("+41 44 273 16 38", "CH", None),
        ("t:0650194800", "DE", None),
        ("09241_Ziegler", "DE", None),
        ("HRB 460 (AG Stendal)", "DE", None),
        # One digit wrong.
        ("0425.250.771", "BE", None),
        ("DE815503561", "DE", None),
        ("20052878", None, None),
    ],
)
def test_only_a_valid_number_counts(text: str, country: str | None, expected: str | None) -> None:
    assert registration(text, country) == expected


@pytest.mark.parametrize(
    ("one", "other", "same"),
    [
        ("Kanters BV", "KANTERS B.V.", True),
        ("Kanters", "Kanters B.V.", True),
        ("Kanters B.V.", "Kanters GmbH", False),
        ("Kanters B.V.", "Kanters Transport B.V.", False),
        ("B.V.", "N.V.", False),
    ],
)
def test_names_are_compared_without_their_spelling(one: str, other: str, same: bool) -> None:
    assert same_name(one, other) is same


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("dechant hoch- und ingenieurbau gmbh", True),
        ("JOHANN BUNTE Bauunternehmung SE & Co. KG", True),
        ("Visser Nederland B.V.", True),
        ("A.Altenbach", False),
        ("Flowserve", False),
    ],
)
def test_a_name_without_a_legal_form_may_be_a_person(name: str, expected: bool) -> None:
    assert has_legal_form(name) is expected


def test_a_company_without_a_number_is_recognised_by_its_name() -> None:
    one, other = (
        Company(name="Kanters B.V.", country="NL"),
        Company(name="KANTERS BV", country="NL"),
    )

    assert one.key == other.key == "name:NL:kanters bv"
