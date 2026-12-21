from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from draftline.core.company_profile import CompanyProfile, load_company_profile

PROFILE_PATH = Path(__file__).parents[2] / "fixtures" / "company_profile.yaml"

# Any: these tests build deliberately invalid YAML-like data.
RawProfile = dict[str, Any]


@pytest.fixture
def raw() -> RawProfile:
    data: RawProfile = yaml.safe_load(PROFILE_PATH.read_text(encoding="utf-8"))
    return deepcopy(data)


def test_the_shipped_profile_holds_the_agreed_rules() -> None:
    rules = load_company_profile(PROFILE_PATH).decision_rules

    assert rules.hard.countries.allowed == ["NL", "BE", "DE"]
    assert rules.hard.preparation.min_calendar_days == 14
    assert (rules.hard.value_eur.min, rules.hard.value_eur.max) == (50_000, 2_500_000)
    assert rules.hard.value_eur.zero_means_missing is True


def test_missing_information_is_handled_as_agreed() -> None:
    hard = load_company_profile(PROFILE_PATH).decision_rules.hard

    assert hard.countries.if_not_stated == "needs_human"
    assert hard.core_work.if_not_stated == "needs_human"
    assert hard.preparation.if_not_stated == "needs_human"
    assert hard.excluded_work.if_not_stated == "pass"
    assert hard.credentials.if_not_stated == "pass_with_note"
    assert hard.value_eur.if_not_stated == "pass_with_note"


def test_vca_two_star_covers_one_star_and_the_german_scheme() -> None:
    held = load_company_profile(PROFILE_PATH).decision_rules.hard.credentials.held

    assert {c.name: c.covers for c in held} == {
        "ISO 9001": [],
        "VCA**": ["VCA*", "SCC*", "SCC**"],
    }


@pytest.mark.parametrize(
    ("rule", "field", "value", "message"),
    [
        ("countries", "allowed", ["NL", "XX"], "unknown country code"),
        ("countries", "allowed", ["nl"], "unknown country code"),
        ("countries", "allowed", [], "at least 1 item"),
        ("core_work", "cpv_prefixes", ["pumps"], "should match pattern"),
        ("preparation", "min_calendar_days", -1, "greater than or equal to 0"),
        ("preparation", "min_calendar_days", 22, "must not be below min_calendar_days"),
        ("value_eur", "min", 2_500_001, "min must not be above max"),
        ("value_eur", "if_not_stated", "ignore", "Input should be"),
        ("credentials", "equivalent_or_partner", "pass", "Input should be"),
        ("value_eur", "maximum", 1, "Extra inputs are not permitted"),
    ],
)
def test_invalid_hard_rules_are_rejected(
    raw: RawProfile, rule: str, field: str, value: object, message: str
) -> None:
    raw["decision_rules"]["hard"][rule][field] = value

    with pytest.raises(ValidationError, match=message):
        CompanyProfile.model_validate(raw)


def test_a_missing_hard_rule_is_rejected(raw: RawProfile) -> None:
    del raw["decision_rules"]["hard"]["preparation"]

    with pytest.raises(ValidationError, match="Field required"):
        CompanyProfile.model_validate(raw)


def test_a_profile_not_marked_as_fictional_is_rejected(raw: RawProfile) -> None:
    raw["fictional"] = False

    with pytest.raises(ValidationError, match="fictional"):
        CompanyProfile.model_validate(raw)
