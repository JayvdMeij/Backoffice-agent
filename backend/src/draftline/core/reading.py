"""Read saved drafts. The API and the MCP server both show these."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from draftline.core.db.tables import DraftRow, EvalCaseRow, ExecutionRow, FollowUpRow
from draftline.core.drafts import ActionResult, DraftView, SourceText
from draftline.core.evals.cases import CorrectionField
from draftline.core.feedback import NewCase
from draftline.core.models import StrictModel
from draftline.core.workflow import UnknownWorkflowError, get_workflow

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


def list_drafts(
    sessions: sessionmaker[Session],
    *,
    status: DraftStatus | None = None,
    workflow: str | None = None,
    limit: int = 25,
    offset: int = 0,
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


def find_draft(draft_id: UUID, sessions: sessionmaker[Session]) -> DraftDetail | None:
    """Return one draft with its sources, or None when it does not exist."""
    with sessions() as session:
        row = session.get(DraftRow, draft_id)
        if row is None:
            return None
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
