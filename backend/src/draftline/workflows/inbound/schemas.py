"""Input, agent output and draft of the inbound workflow."""

from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import Field, model_validator

from draftline.core.drafts import SourceRef
from draftline.core.models import StrictModel

Outcome = Literal["reply", "ask_customer", "needs_human", "no_reply"]
Team = Literal["support", "sales", "other"]
Kind = Literal[
    "complaint",
    "information",
    "order_status",
    "other",
    "price_request",
    "urgent_breakdown",
    "work_request",
]
Detail = Literal[
    "location", "order_number", "pump_type", "quantity", "serial_number", "symptoms"
]  # fmt: skip


class InboundInput(StrictModel):
    """One email: a made-up one from the fixtures, or a file in the inbox folder."""

    fixture: Annotated[str, Field(pattern=r"^[\w-]+\.eml$")] | None = None
    inbox: Annotated[str, Field(pattern=r"^[^/\\:\x00]+\.eml$")] | None = None
    sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")] | None = None
    """Of the file in the inbox, so another email with the same file name is new work."""

    @model_validator(mode="after")
    def _exactly_one(self) -> Self:
        if (self.fixture is None) == (self.inbox is None):
            raise ValueError("give a fixture or a file in the inbox")
        if (self.inbox is None) != (self.sha256 is None):
            raise ValueError("a file in the inbox needs a sha256, a fixture has none")
        return self


class Article(StrictModel):
    """One article of the knowledge base. All of them are made up."""

    id: Annotated[str, Field(pattern=r"^[a-z][a-z-]*$")]
    title: str
    team: Team
    needs: list[Detail] = Field(default_factory=list)
    """What a customer has to tell us before this article answers the question."""
    text: str
    to_do: str | None = None
    """What a colleague still has to do when this article is used in a reply."""


class Question(StrictModel):
    """One thing the customer asks or reports."""

    kind: Kind
    question: str
    team: Team
    mail_quote: SourceRef
    given: list[Detail]
    answer: str | None
    answer_sources: list[SourceRef]


class Reading(StrictModel):
    """The answer of the agent. It does not say what to do with the email."""

    summary: str
    language: Literal["dutch", "english", "other"]
    mail_type: Literal["customer", "spam", "nothing_asked"]
    questions: list[Question]
    suspicious_text: list[SourceRef]


class Handled(StrictModel):
    """What the reply does with one question."""

    kind: Kind
    question: str
    status: Literal["answered", "asks_details", "acknowledged", "open"]
    why: str
    missing: list[Detail]
    sources: list[SourceRef]


class InboundDraft(StrictModel):
    """The proposal a reviewer sees."""

    sender: str
    """Where the reply goes to. Taken from the email by code, never by the model."""
    subject: str
    message_id: str | None
    received: datetime | None
    attachments: list[str]
    reply_to_differs: bool
    outcome: Outcome
    teams: list[Team]
    urgent: bool
    language: Literal["dutch", "english", "other"]
    summary: str
    handled: list[Handled]
    kinds: list[Kind]
    articles: list[str]
    missing: list[Detail]
    unanswered: int
    """How many questions a colleague still has to answer."""
    rejected_answers: list[str]
    """Answers of the model that code refused, with the reason."""
    to_do: list[str]
    """What the reply says that we will do."""
    reply: str | None
    unverified_quotes: list[SourceRef]
    suspicious_text: list[SourceRef]
