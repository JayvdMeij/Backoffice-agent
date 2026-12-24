"""What a workflow produces, and what a reviewer approves."""

import hashlib
import json
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, JsonValue

from draftline.core.models import StrictModel


class SourceText(StrictModel):
    """A piece of the input that a claim can point to. Saved with the draft."""

    id: str
    text: str


# Models see this docstring as part of the output schema, so changing it changes every
# request and makes the recordings of mock mode useless.
class SourceRef(StrictModel):
    """Where a claim comes from. The quote is literal, in the language of the notice."""

    segment_id: str
    quote: str


class Fact(StrictModel):
    """A value to show, such as a deadline."""

    label: str
    value: str


class Claim(StrictModel):
    """Something the draft says, with the text it is based on."""

    label: str
    text: str
    status: Literal["good", "bad", "unsure", "neutral"] = "neutral"
    sources: list[SourceRef] = Field(default_factory=list)


class ClaimGroup(StrictModel):
    """Claims that belong together, such as the findings for one lot."""

    title: str
    claims: list[Claim]


class EditableText(StrictModel):
    """Text that a reviewer may change before approving, such as a reply."""

    label: str
    text: str


class DraftView(StrictModel):
    """A draft in a form every reviewer screen and eval can show, whatever the workflow."""

    title: str
    summary: str
    outcome: str | None = None
    """The proposal in a word or two."""
    warnings: list[Claim] = Field(default_factory=list)
    """What the reviewer has to see first."""
    notes: list[str] = Field(default_factory=list)
    facts: list[Fact] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)
    """Information the agent reports as missing instead of guessing."""
    groups: list[ClaimGroup] = Field(default_factory=list)
    editable: EditableText | None = None
    """Only for a workflow that is ``Editable``."""
    link: str | None = None
    """Where to read the original. Built by our code, never taken from the input."""
    on_approval: str = ""
    """What happens when someone approves this draft."""


class ActionResult(StrictModel):
    """What happened after an approved draft was executed."""

    summary: str
    reference: str | None = None


def draft_payload(draft: BaseModel) -> dict[str, JsonValue]:
    """Return the draft as plain JSON data."""
    return draft.model_dump(mode="json")


def payload_hash(payload: dict[str, JsonValue]) -> str:
    """Hash JSON data. Key order does not matter, because Postgres does not keep it."""
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def input_payload(item: BaseModel) -> dict[str, JsonValue]:
    """Return the input of a run as plain JSON data, without empty fields."""
    return item.model_dump(mode="json", exclude_none=True)


def input_hash(item: BaseModel) -> str:
    """Recognise the same input later."""
    return payload_hash(input_payload(item))


_ISSUED_BY_QUEUE = object()


@dataclass(frozen=True, slots=True)
class ApprovedDraft[DraftT: BaseModel]:
    """Proof that a reviewer approved this exact draft. Only the approval queue creates it."""

    draft_id: UUID
    draft: DraftT
    approved_by: str
    issued: object

    def __post_init__(self) -> None:
        if self.issued is not _ISSUED_BY_QUEUE:
            raise PermissionError("only the approval queue can issue an ApprovedDraft")


def issue_approved_draft[DraftT: BaseModel](
    draft_id: UUID, draft: DraftT, approved_by: str
) -> ApprovedDraft[DraftT]:
    """Create the proof. For ``draftline.core.approval`` only; a test guards this."""
    return ApprovedDraft(draft_id, draft, approved_by, _ISSUED_BY_QUEUE)
