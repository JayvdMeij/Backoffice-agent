"""Look at drafts and decide about them."""

import logging
from datetime import UTC, datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from pydantic import Field, StringConstraints

from draftline.api.sessions import AppSettings, Database, Reviewer
from draftline.core import reading
from draftline.core.approval import MAX_EDITED_TEXT, ApprovalError, ApprovalQueue
from draftline.core.config import Settings
from draftline.core.context import ActionContext
from draftline.core.feedback import FeedbackError, make_eval_case
from draftline.core.models import StrictModel
from draftline.core.reading import DraftDetail, DraftList, DraftStatus
from draftline.core.workflow import AnyWorkflow, UnknownWorkflowError, get_workflow

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/drafts")


class Correction(StrictModel):
    """What the draft should have been."""

    correction: Annotated[dict[str, list[str]], Field(max_length=20)]


class Approval(StrictModel):
    """An approval, with the text of the reviewer when they changed it."""

    edited_text: Annotated[str, Field(max_length=MAX_EDITED_TEXT)] | None = None


class Rejection(StrictModel):
    """Why a draft is wrong."""

    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


@router.get("")
def list_drafts(
    sessions: Database,
    status: DraftStatus | None = None,
    workflow: Annotated[str | None, Query(max_length=64)] = None,
    limit: Annotated[int, Field(ge=1, le=100)] = 25,
    offset: Annotated[int, Field(ge=0)] = 0,
) -> DraftList:
    """List drafts, newest first."""
    return reading.list_drafts(
        sessions, status=status, workflow=workflow, limit=limit, offset=offset
    )


@router.get("/{draft_id}")
def get_draft(draft_id: UUID, sessions: Database) -> DraftDetail:
    """Return one draft with its sources."""
    draft = reading.find_draft(draft_id, sessions)
    if draft is None:
        raise HTTPException(404, "there is no such draft")
    return draft


@router.post("/{draft_id}/approve")
def approve(
    draft_id: UUID,
    actor: Reviewer,
    sessions: Database,
    settings: AppSettings,
    approval: Approval | None = None,
) -> DraftDetail:
    """Approve a draft and carry it out right away.

    When the action fails, the answer is still 200: the approval is final, and the draft
    shows what went wrong.
    """
    workflow = _workflow_of(get_draft(draft_id, sessions))
    queue = ApprovalQueue(sessions)
    try:
        queue.approve(draft_id, actor, workflow, approval.edited_text if approval else None)
    except ApprovalError as error:
        raise HTTPException(409, str(error)) from error
    try:
        queue.execute(draft_id, workflow, _action_context(settings))
    except Exception:
        logger.exception("The action for draft %s failed", draft_id)
    return get_draft(draft_id, sessions)


@router.post("/{draft_id}/reject")
def reject(
    draft_id: UUID, rejection: Rejection, actor: Reviewer, sessions: Database
) -> DraftDetail:
    """Reject a draft with a reason."""
    get_draft(draft_id, sessions)
    try:
        ApprovalQueue(sessions).reject(draft_id, actor, rejection.reason)
    except ApprovalError as error:
        raise HTTPException(409, str(error)) from error
    return get_draft(draft_id, sessions)


@router.post("/{draft_id}/eval-case")
def make_case(
    draft_id: UUID,
    correction: Correction,
    actor: Reviewer,
    sessions: Database,
    settings: AppSettings,
) -> DraftDetail:
    """Make an eval case from a rejected draft."""
    workflow = _workflow_of(get_draft(draft_id, sessions))
    try:
        make_eval_case(
            draft_id,
            correction.correction,
            actor,
            workflow=workflow,
            sessions=sessions,
            settings=settings,
            now=datetime.now(UTC),
        )
    except FeedbackError as error:
        raise HTTPException(409, str(error)) from error
    return get_draft(draft_id, sessions)


def _workflow_of(draft: DraftDetail) -> AnyWorkflow:
    try:
        return get_workflow(draft.workflow)
    except UnknownWorkflowError as error:
        raise HTTPException(409, str(error)) from error


def _action_context(settings: Settings) -> ActionContext:
    return ActionContext(as_of=datetime.now(UTC).date(), outbox=settings.outbox_dir)
