"""Look at runs and their steps."""

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, HTTPException
from pydantic import Field, JsonValue
from sqlalchemy import func, select

from draftline.api.sessions import Database
from draftline.core.db.tables import DraftRow, RunRow, StepRow
from draftline.core.models import StrictModel

router = APIRouter(prefix="/runs")


class Run(StrictModel):
    """One run of a workflow."""

    id: UUID
    workflow: str
    workflow_version: str
    mode: str
    as_of: date
    status: str
    error: str | None
    cost_usd: Decimal
    started_at: datetime
    seconds: float | None
    """None while it is running."""
    steps: int


class Step(StrictModel):
    """One model call."""

    name: str
    status: str
    model: str
    prompt: str
    prompt_hash: str
    input_refs: list[str]
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal
    duration_ms: int
    output: JsonValue
    error: str | None


class RunList(StrictModel):
    """A page of runs, newest first."""

    runs: list[Run]
    total: int


class RunDetail(StrictModel):
    """A run with its steps and the draft it made."""

    run: Run
    steps: list[Step]
    draft_id: UUID | None


@router.get("")
def list_runs(
    sessions: Database,
    limit: Annotated[int, Field(ge=1, le=100)] = 25,
    offset: Annotated[int, Field(ge=0)] = 0,
) -> RunList:
    """List runs, newest first."""
    steps = (
        select(func.count()).where(StepRow.run_id == RunRow.id).correlate(RunRow).scalar_subquery()
    )
    query = select(RunRow, steps).order_by(RunRow.started_at.desc(), RunRow.id)
    with sessions() as session:
        total = session.scalar(select(func.count()).select_from(RunRow)) or 0
        rows = session.execute(query.limit(limit).offset(offset)).all()
    return RunList(runs=[_run(row, count) for row, count in rows], total=total)


@router.get("/{run_id}")
def get_run(run_id: UUID, sessions: Database) -> RunDetail:
    """Return one run with every step."""
    with sessions() as session:
        row = session.get(RunRow, run_id)
        if row is None:
            raise HTTPException(404, "there is no such run")
        steps = session.scalars(
            select(StepRow).where(StepRow.run_id == run_id).order_by(StepRow.id)
        ).all()
        draft_id = session.scalar(select(DraftRow.id).where(DraftRow.run_id == run_id))
    return RunDetail(
        run=_run(row, len(steps)),
        steps=[
            Step.model_validate({name: getattr(step, name) for name in Step.model_fields})
            for step in steps
        ],
        draft_id=draft_id,
    )


def _run(row: RunRow, steps: int) -> Run:
    took = row.finished_at - row.started_at if row.finished_at else None
    return Run(
        id=row.id,
        workflow=row.workflow,
        workflow_version=row.workflow_version,
        mode=row.mode,
        as_of=row.as_of,
        status=row.status,
        error=row.error,
        cost_usd=row.cost_usd,
        started_at=row.started_at,
        seconds=took.total_seconds() if took else None,
        steps=steps,
    )
