"""Input, agent output and draft of the tender workflow."""

from datetime import date
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from draftline.core.models import StrictModel

Decision = Literal["go", "no_go", "needs_human"]
Status = Literal["met", "not_met", "unclear", "not_stated"]
Criterion = Literal[
    "countries", "core_work", "excluded_work", "credentials", "preparation", "value_eur"
]


class TenderInput(StrictModel):
    """Which notice to assess: a number on TED, or a saved file for tests and evals."""

    notice: Annotated[str, Field(pattern=r"^\d{1,8}-\d{4}$")] | None = None
    fixture: Annotated[str, Field(pattern=r"^[\w-]+\.xml$")] | None = None

    @model_validator(mode="after")
    def _exactly_one(self) -> Self:
        if (self.notice is None) == (self.fixture is None):
            raise ValueError("give either a notice or a fixture")
        return self


class SourceRef(StrictModel):
    """Where a claim comes from. The quote is literal, in the language of the notice."""

    segment_id: str
    quote: str


class CoreWork(StrictModel):
    """Is this lot about the pumps and services we offer?"""

    answer: Literal[
        "our_pumps", "partly_our_pumps", "only_other_pumps", "not_about_pumps", "unclear"
    ]
    reason: str
    sources: list[SourceRef]


class ExcludedWork(StrictModel):
    """Is this lot work that we never do?"""

    answer: Literal["none", "partly", "entirely", "unclear"]
    reason: str
    sources: list[SourceRef]


class DemandedPaper(StrictModel):
    """A certificate or official recognition that the notice demands."""

    name: str
    holder: Literal["company", "staff"]
    status: Literal["held", "not_held", "alternative_accepted", "unclear"]
    reason: str
    source: SourceRef


class LotAssessment(StrictModel):
    """What the agent thinks of one lot."""

    lot_id: str
    core_work: CoreWork
    excluded_work: ExcludedWork
    papers: list[DemandedPaper]


class Requirement(StrictModel):
    """Something a bidder must have or do."""

    description: str
    kind: Literal[
        "certificate", "reference", "financial", "insurance", "technical", "staff", "legal", "other"
    ]
    lot_ids: list[str]
    source: SourceRef


class Contradiction(StrictModel):
    """The text says something else than a fixed field."""

    field: Literal["deadline", "value", "country"]
    explanation: str
    source: SourceRef


class StatedValue(StrictModel):
    """A contract value that is written in the text. Without a lot id: for the whole tender."""

    lot_id: str | None
    amount: int
    currency: str
    source: SourceRef


class Assessment(StrictModel):
    """The answer of the agent. It does not contain a decision."""

    summary: str
    lots: list[LotAssessment]
    requirements: list[Requirement]
    stated_values: list[StatedValue]
    contradictions: list[Contradiction]
    suspicious_text: list[SourceRef]


class Finding(StrictModel):
    """The result for one hard criterion."""

    criterion: Criterion
    status: Status
    reason: str
    sources: list[SourceRef] = Field(default_factory=list)


class LotResult(StrictModel):
    """The proposal for one lot."""

    lot_id: str
    title: str
    decision: Decision
    findings: list[Finding]


class TenderDraft(StrictModel):
    """The go/no-go proposal a reviewer sees."""

    notice: str
    url: str
    title: str
    buyer: str
    published: date
    decision: Decision
    relevance: Literal["relevant", "not_relevant", "uncertain"] | None
    """None when code already rejected the tender, so no agent looked at the text."""
    failed_criteria: list[Criterion]
    """Why it is no_go. Empty for other decisions."""
    open_criteria: list[Criterion]
    """What a person has to look at. Empty for other decisions than needs_human."""
    summary: str
    submission_deadline: date | None
    estimated_value: Decimal | None
    currency: str | None
    lots: list[LotResult]
    requirements: list[Requirement]
    contradictions: list[Contradiction]
    suspicious_text: list[SourceRef]
    """Hidden instructions in the notice. A warning only, see ADR 0011."""
    unverified_quotes: list[SourceRef]
    """Quotes that are not in the notice. What they support does not count."""
    missing: list[Literal["estimated_value", "submission_deadline", "place_of_performance"]]
    notes: list[str]
