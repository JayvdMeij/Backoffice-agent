"""What a workflow produces, and what a reviewer approves."""

import hashlib
import json
from dataclasses import dataclass
from uuid import UUID

from pydantic import BaseModel, Field, JsonValue

from draftline.core.models import StrictModel


class DraftView(StrictModel):
    """A draft in a form every reviewer screen and eval can show, whatever the workflow."""

    title: str
    summary: str
    missing: list[str] = Field(default_factory=list)
    """Information the agent reports as missing instead of guessing."""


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
