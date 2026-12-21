"""The company profile and the rules that decide whether a tender fits.

This module only describes and validates the rules. Applying them to a tender is
part of the tender workflow. See docs/design.md for what each rule means.
"""

from pathlib import Path
from typing import Annotated, Literal, Self

import yaml
from pydantic import AfterValidator, Field, model_validator

from draftline.core.models import StrictModel

# Accepted country codes: EU, EEA, Switzerland and the United Kingdom.
EUROPEAN_COUNTRIES = frozenset(
    [
        "AT",
        "BE",
        "BG",
        "CH",
        "CY",
        "CZ",
        "DE",
        "DK",
        "EE",
        "ES",
        "FI",
        "FR",
        "GB",
        "GR",
        "HR",
        "HU",
        "IE",
        "IS",
        "IT",
        "LI",
        "LT",
        "LU",
        "LV",
        "MT",
        "NL",
        "NO",
        "PL",
        "PT",
        "RO",
        "SE",
        "SI",
        "SK",
    ]
)


def _known_country(code: str) -> str:
    if code not in EUROPEAN_COUNTRIES:
        raise ValueError(f"unknown country code: {code!r}")
    return code


CountryCode = Annotated[str, AfterValidator(_known_country)]
CpvPrefix = Annotated[str, Field(pattern=r"^\d{2,8}$")]
LanguageCode = Annotated[str, Field(pattern=r"^[a-z]{2}$")]
Label = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*$")]
Text = Annotated[str, Field(min_length=1)]

IfNotStated = Literal["needs_human", "pass", "pass_with_note"]
"""What happens when the notice says nothing about a criterion."""


class CountryRule(StrictModel):
    """The work must take place in one of these countries."""

    allowed: list[CountryCode] = Field(min_length=1)
    if_not_stated: IfNotStated


class CoreWorkRule(StrictModel):
    """The tender must be about pumps or pump maintenance."""

    cpv_prefixes: list[CpvPrefix] = Field(min_length=1)
    if_not_stated: IfNotStated


class ExcludedWorkRule(StrictModel):
    """Work the company does not do, even when it involves pumps."""

    items: list[Label]
    cpv_prefixes: list[CpvPrefix]
    if_not_stated: IfNotStated


class Credential(StrictModel):
    """A certificate or recognition the company holds, and lower levels it covers."""

    name: Text
    covers: list[Text] = Field(default_factory=list)


class CredentialRule(StrictModel):
    """Mandatory certificates and recognitions must be held."""

    held: list[Credential]
    equivalent_or_partner: Literal["needs_human"]
    if_not_stated: IfNotStated


class PreparationRule(StrictModel):
    """Calendar days between ``as_of`` and the first submission deadline.

    Exactly ``min_calendar_days`` is enough.
    """

    min_calendar_days: int = Field(ge=0)
    if_not_stated: IfNotStated


class ValueRule(StrictModel):
    """Bounds for the contract value in euros, both inclusive."""

    min: int = Field(ge=0)
    max: int = Field(ge=0)
    if_not_stated: IfNotStated

    @model_validator(mode="after")
    def _min_not_above_max(self) -> Self:
        if self.min > self.max:
            raise ValueError("min must not be above max")
        return self


class HardRules(StrictModel):
    """Criteria that decide the outcome."""

    countries: CountryRule
    core_work: CoreWorkRule
    excluded_work: ExcludedWorkRule
    credentials: CredentialRule
    preparation: PreparationRule
    value_eur: ValueRule


class SoftRules(StrictModel):
    """Points of attention. They never change the outcome."""

    preferred_sectors: list[Label]
    tight_preparation_days: int = Field(ge=0)
    languages: list[LanguageCode]


class DecisionRules(StrictModel):
    """All rules used to propose go, no_go or needs_human."""

    hard: HardRules
    soft: SoftRules

    @model_validator(mode="after")
    def _tight_period_not_below_minimum(self) -> Self:
        if self.soft.tight_preparation_days < self.hard.preparation.min_calendar_days:
            raise ValueError("tight_preparation_days must not be below min_calendar_days")
        return self


class CompanyProfile(StrictModel):
    """The fictional company the platform works for."""

    name: Text
    fictional: Literal[True]
    summary: Text
    products: list[Text] = Field(min_length=1)
    suitable_for: Text
    not_supplied: list[Text]
    services: list[Text] = Field(min_length=1)
    decision_rules: DecisionRules


def load_company_profile(path: Path) -> CompanyProfile:
    """Read and validate a company profile from a YAML file."""
    return CompanyProfile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
