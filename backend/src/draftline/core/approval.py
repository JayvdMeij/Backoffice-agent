"""The approval queue: nothing is carried out without a reviewer. See ADR 0007."""

from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ValidationError
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from draftline.core.context import ActionContext
from draftline.core.db.tables import DraftRow, ExecutionRow
from draftline.core.drafts import (
    ActionResult,
    ApprovedDraft,
    DraftView,
    draft_payload,
    input_payload,
    issue_approved_draft,
    payload_hash,
)
from draftline.core.redaction import redact_text
from draftline.core.workflow import AnyWorkflow, Editable

MAX_EDITED_TEXT = 20_000


class ApprovalError(Exception):
    """The queue refused to decide on or carry out a draft."""


@dataclass(frozen=True, slots=True)
class Actor:
    """A signed-in user."""

    user_id: str
    role: Literal["reviewer", "viewer"]


class ApprovalQueue:
    """Stores drafts, records decisions and carries out approved drafts once."""

    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def submit(
        self, run_id: UUID, workflow: AnyWorkflow, item: BaseModel, draft: BaseModel
    ) -> UUID:
        """Add a draft that waits for a decision, with everything needed to judge it."""
        payload = draft_payload(draft)
        row = DraftRow(
            run_id=run_id,
            workflow=workflow.name,
            workflow_version=workflow.version,
            payload=payload,
            payload_hash=payload_hash(payload),
            input=input_payload(item),
            view=workflow.to_view(draft).model_dump(mode="json"),
            sources=[source.model_dump(mode="json") for source in workflow.sources(item)],
        )
        with self._sessions.begin() as session:
            session.add(row)
        return row.id

    def approve(
        self,
        draft_id: UUID,
        actor: Actor,
        workflow: AnyWorkflow,
        edited_text: str | None = None,
    ) -> None:
        """Approve a pending draft. Refuses one that this version could not carry out.

        ``edited_text`` replaces the text that the reviewer may change. The draft itself keeps
        what the workflow made.
        """
        self._decide(draft_id, actor, "approved", None, workflow, edited_text)

    def reject(self, draft_id: UUID, actor: Actor, reason: str) -> None:
        """Reject a pending draft. The reason can become an eval case later."""
        if not reason.strip():
            raise ApprovalError("a rejection needs a reason")
        self._decide(draft_id, actor, "rejected", reason.strip())

    def _decide(
        self,
        draft_id: UUID,
        actor: Actor,
        status: str,
        reason: str | None,
        workflow: AnyWorkflow | None = None,
        edited_text: str | None = None,
    ) -> None:
        if actor.role != "reviewer":
            raise ApprovalError("only a reviewer can decide")
        if not actor.user_id.strip():
            raise ApprovalError("a decision needs a user")
        with self._sessions.begin() as session:
            row = _locked_draft(session, draft_id)
            if row.status != "pending":
                raise ApprovalError(f"draft {draft_id} is already {row.status}")
            if workflow and not _fits(row, workflow):
                raise ApprovalError(
                    "this draft was made by an older version; reject it and run it again"
                )
            edited_text = _checked_edit(row, workflow, edited_text)
            session.execute(
                update(DraftRow)
                .where(DraftRow.id == draft_id)
                .values(
                    status=status,
                    reason=reason,
                    edited_text=edited_text,
                    decided_by=actor.user_id,
                    decided_at=func.now(),
                )
            )

    def execute(self, draft_id: UUID, workflow: AnyWorkflow, ctx: ActionContext) -> ActionResult:
        """Carry out an approved draft. Works once per draft, also after a failure."""
        approved = self._start(draft_id, workflow)
        try:
            result = workflow.execute(approved, ctx)
        except Exception as error:
            message = f"{type(error).__name__}: {redact_text(str(error))}"
            self._finish(draft_id, "failed", error=message)
            raise
        self._finish(draft_id, "succeeded", result=result)
        return result

    def _start(self, draft_id: UUID, workflow: AnyWorkflow) -> ApprovedDraft[BaseModel]:
        """Check everything again and save that the action is about to happen."""
        with self._sessions.begin() as session:
            row = _locked_draft(session, draft_id)
            if row.status != "approved" or row.decided_by is None:
                raise ApprovalError(f"draft {draft_id} is {row.status}, not approved")
            if row.workflow != workflow.name:
                raise ApprovalError(f"draft {draft_id} belongs to workflow {row.workflow!r}")
            if payload_hash(row.payload) != row.payload_hash:
                raise ApprovalError(f"the content of draft {draft_id} does not match its hash")
            if session.scalar(select(ExecutionRow.id).where(ExecutionRow.draft_id == draft_id)):
                raise ApprovalError(f"draft {draft_id} was already carried out")
            draft: BaseModel = workflow.draft_model.model_validate(row.payload)
            if row.edited_text is not None:
                if not isinstance(workflow, Editable):
                    raise ApprovalError(f"workflow {workflow.name!r} cannot use a changed text")
                draft = workflow.with_text(draft, row.edited_text)
            session.add(ExecutionRow(draft_id=draft_id))
            return issue_approved_draft(draft_id, draft, row.decided_by)

    def _finish(
        self,
        draft_id: UUID,
        status: str,
        *,
        result: ActionResult | None = None,
        error: str | None = None,
    ) -> None:
        with self._sessions.begin() as session:
            session.execute(
                update(ExecutionRow)
                .where(ExecutionRow.draft_id == draft_id)
                .values(
                    status=status,
                    result=result.model_dump(mode="json") if result else None,
                    error=error,
                    finished_at=func.now(),
                )
            )


def _fits(row: DraftRow, workflow: AnyWorkflow) -> bool:
    """Tell whether a reviewer could see this draft, and this version can carry it out."""
    if row.view is None:
        return False
    try:
        workflow.draft_model.model_validate(row.payload)
    except ValidationError:
        return False
    return True


def _checked_edit(row: DraftRow, workflow: AnyWorkflow | None, text: str | None) -> str | None:
    """Return the text to save, or None when nothing was changed."""
    if text is None:
        return None
    original = DraftView.model_validate(row.view).editable if row.view else None
    if original is None or not isinstance(workflow, Editable):
        raise ApprovalError("the text of this draft cannot be changed")
    text = text.replace("\r\n", "\n").strip()
    if not text or "\x00" in text:
        raise ApprovalError("the changed text is empty or cannot be saved")
    if len(text) > MAX_EDITED_TEXT:
        raise ApprovalError(f"the changed text is longer than {MAX_EDITED_TEXT} characters")
    return None if text == original.text.strip() else text


def _locked_draft(session: Session, draft_id: UUID) -> DraftRow:
    """Read a draft and make others wait, so two people cannot act on it at once."""
    row = session.scalar(select(DraftRow).where(DraftRow.id == draft_id).with_for_update())
    if row is None:
        raise ApprovalError(f"there is no draft {draft_id}")
    return row
