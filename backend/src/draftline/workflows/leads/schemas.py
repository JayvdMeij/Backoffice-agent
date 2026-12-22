"""Input, agent output and draft of the leads workflow."""

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from draftline.core.drafts import SourceRef
from draftline.core.models import StrictModel
from draftline.workflows.leads.companies import Company

Outcome = Literal["lead", "no_lead", "needs_human"]
Role = Literal["contractor", "owner"]
Why = Literal[
    "contractor_needs_pumps",
    "maintenance_is_open",
    "not_our_pumps",
    "contractor_has_pumps",
    "already_installed",
    "outside_our_area",
    "unclear",
]


class LeadInput(StrictModel):
    """One signal: a lot of an awarded contract, or a news item from the fixtures."""

    award: Annotated[str, Field(pattern=r"^\d{1,8}-\d{4}$")] | None = None
    fixture: Annotated[str, Field(pattern=r"^[\w-]+\.xml$")] | None = None
    """A saved award, for tests and evals."""
    lot: Annotated[str, Field(pattern=r"^lot-\d+$")] | None = None
    news: Annotated[str, Field(pattern=r"^[\w-]+\.yaml$")] | None = None

    @model_validator(mode="after")
    def _exactly_one(self) -> Self:
        if sum(value is not None for value in (self.award, self.fixture, self.news)) != 1:
            raise ValueError("give an award, a fixture or a news item")
        if (self.lot is None) != (self.news is not None):
            raise ValueError("an award needs a lot, a news item has none")
        return self


class NewsItem(StrictModel):
    """A news item. All of them are made up."""

    title: str
    publisher: str
    published: date
    text: str


class PumpNeed(StrictModel):
    """Does this work need pumps that we supply?"""

    answer: Literal["our_pumps", "only_other_pumps", "no_pumps", "unclear"]
    reason: str
    sources: list[SourceRef]


class PumpRole(StrictModel):
    """Is the contract about pumps, or are pumps a part of something larger?"""

    answer: Literal["part_of_larger_work", "already_installed", "the_contract_itself", "unclear"]
    reason: str
    sources: list[SourceRef]


class Maintenance(StrictModel):
    """Is the maintenance of the pumps still open?"""

    answer: Literal["open", "arranged", "not_stated"]
    reason: str
    sources: list[SourceRef]


class NamedCompany(StrictModel):
    """A company that the text names."""

    name: str
    source: SourceRef


class Place(StrictModel):
    """Where the work is."""

    answer: Literal["netherlands", "belgium", "germany", "elsewhere", "not_stated"]
    sources: list[SourceRef]


class Qualification(StrictModel):
    """The answer of the agent. It does not say whether this is a lead."""

    summary: str
    pumps: PumpNeed
    pump_role: PumpRole
    maintenance: Maintenance
    contractor: NamedCompany | None
    owner: NamedCompany | None
    place: Place
    suspicious_text: list[SourceRef]


class LeadDraft(StrictModel):
    """The proposal a reviewer sees."""

    signal: str
    """What this is about, always the same for the same lot or news item."""
    kind: Literal["award", "news"]
    title: str
    url: str | None
    published: date
    outcome: Outcome
    why: Why
    lead_role: Role | None
    """Who the lead is. None when there is no lead, or when a person has to say who."""
    company: Company | None
    """The company that goes to the CRM. Nothing is written when this is empty."""
    contractors: list[Company]
    owners: list[Company]
    summary: str
    reason: str
    contract_value: Decimal | None
    """What the whole contract is worth. That is not what we could earn."""
    currency: str | None
    assessment: Qualification
    unverified_quotes: list[SourceRef]
    missing: list[Literal["contractor", "owner", "contract_value", "maintenance", "country"]]
    notes: list[str]
    destination: Literal["hubspot", "file"]
    """Where an approved lead goes. In the draft, so it cannot change after the approval."""
