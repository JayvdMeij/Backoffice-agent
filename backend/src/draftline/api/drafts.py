"""Look at drafts and decide about them."""

import logging
from datetime import UTC, datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from pydantic import Field, StringConstraints
from sqlalchemy import func, select

from draftline.api.sessions import AppSettings, Database, Reviewer
from draftline.core.approval import MAX_EDITED_TEXT, ApprovalError, ApprovalQueue
from draftline.core.config import Settings
from draftline.core.context import ActionContext
from draftline.core.db.tables import DraftRow, EvalCaseRow, ExecutionRow, FollowUpRow
from draftline.core.drafts import ActionResult, DraftView, SourceText
from draftline.core.evals.cases import CorrectionField
from draftline.core.feedback import FeedbackError, NewCase, make_eval_case
from draftline.core.models import StrictModel
from draftline.core.workflow import AnyWorkflow, UnknownWorkflowError, get_workflow

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/drafts")

DraftStatus = Literal["pending", "approved", "rejected"]
_OLD = DraftView(title="Draft from an older version", summary="Its details were not saved yet.")


class DraftSummary(StrictModel):
    """One line in the list."""

    id: UUID
    workflow: str
    title: str
    outcome: str | None
    warnings: int
    status: str
    created_at: datetime


class DraftList(StrictModel):
    """A page of drafts, newest first."""

    drafts: list[DraftSummary]
    total: int
    workflows: list[str]


class Execution(StrictModel):
    """What happened after approval."""

    status: str
    result: ActionResult | None
    error: str | None


class FollowUp(StrictModel):
    """What another system said about the result, and when we first saw it."""

    state: str
    seen_at: datetime


class DraftDetail(StrictModel):
    """Everything a reviewer needs to decide."""

    id: UUID
    run_id: UUID
    workflow: str
    workflow_version: str
    view: DraftView
    sources: list[SourceText]
    status: str
    decided_by: str | None
    decided_at: datetime | None
    reason: str | None
    edited_text: str | None
    """The text as the reviewer changed it. The view keeps what the workflow made."""
    created_at: datetime
    execution: Execution | None
    follow_ups: list[FollowUp]
    """Newest first. Empty when nobody looked yet."""
    correction_fields: list[CorrectionField]
    """The form for an eval case. Empty when this draft cannot become one."""
    eval_case: NewCase | None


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
    query = select(DraftRow)
    if status:
        query = query.where(DraftRow.status == status)
    if workflow:
        query = query.where(DraftRow.workflow == workflow)
    with sessions() as session:
        total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
        rows = session.scalars(
            query.order_by(DraftRow.created_at.desc(), DraftRow.id).limit(limit).offset(offset)
        ).all()
        workflows = session.scalars(
            select(DraftRow.workflow).distinct().order_by(DraftRow.workflow)
        ).all()
    return DraftList(drafts=[_summary(row) for row in rows], total=total, workflows=[*workflows])


@router.get("/{draft_id}")
def get_draft(draft_id: UUID, sessions: Database) -> DraftDetail:
    """Return one draft with its sources."""
    with sessions() as session:
        row = session.get(DraftRow, draft_id)
        if row is None:
            raise HTTPException(404, "there is no such draft")
        done = session.scalar(select(ExecutionRow).where(ExecutionRow.draft_id == draft_id))
        made = session.get(EvalCaseRow, draft_id)
        seen = session.scalars(
            select(FollowUpRow)
            .where(FollowUpRow.draft_id == draft_id)
            .order_by(FollowUpRow.id.desc())
        ).all()
    return DraftDetail(
        id=row.id,
        run_id=row.run_id,
        workflow=row.workflow,
        workflow_version=row.workflow_version,
        view=_view(row),
        sources=[SourceText.model_validate(source) for source in row.sources or []],
        status=row.status,
        decided_by=row.decided_by,
        decided_at=row.decided_at,
        reason=row.reason,
        edited_text=row.edited_text,
        created_at=row.created_at,
        execution=Execution.model_validate(
            {"status": done.status, "result": done.result, "error": done.error}
        )
        if done
        else None,
        follow_ups=[FollowUp(state=item.state, seen_at=item.seen_at) for item in seen],
        correction_fields=_correction_fields(row) if made is None else [],
        eval_case=NewCase.model_validate(made.result) if made else None,
    )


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


def _correction_fields(row: DraftRow) -> list[CorrectionField]:
    if row.status != "rejected" or row.input is None:
        return []
    try:
        return get_workflow(row.workflow).correction_fields
    except UnknownWorkflowError:
        return []


def _view(row: DraftRow) -> DraftView:
    return DraftView.model_validate(row.view) if row.view else _OLD


def _summary(row: DraftRow) -> DraftSummary:
    view = _view(row)
    return DraftSummary(
        id=row.id,
        workflow=row.workflow,
        title=view.title,
        outcome=view.outcome,
        warnings=len(view.warnings),
        status=row.status,
        created_at=row.created_at,
    )


def _workflow_of(draft: DraftDetail) -> AnyWorkflow:
    try:
        return get_workflow(draft.workflow)
    except UnknownWorkflowError as error:
        raise HTTPException(409, str(error)) from error


def _action_context(settings: Settings) -> ActionContext:
    return ActionContext(as_of=datetime.now(UTC).date(), outbox=settings.outbox_dir)
