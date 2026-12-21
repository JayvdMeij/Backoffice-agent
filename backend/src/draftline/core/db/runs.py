"""Store runs and their steps."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from draftline.core.db.tables import RunRow, StepRow
from draftline.core.redaction import redact_text
from draftline.core.trace import StepRecord


class DatabaseTrace:
    """Saves each step right away, so a crash does not lose the steps before it."""

    def __init__(self, sessions: sessionmaker[Session], run_id: UUID) -> None:
        self._sessions = sessions
        self.run_id = run_id

    def record(self, step: StepRecord) -> None:
        """Save one step."""
        with self._sessions.begin() as session:
            session.add(StepRow(run_id=self.run_id, **step.model_dump()))


@contextmanager
def recorded_run(
    sessions: sessionmaker[Session], *, workflow: str, version: str, mode: str, as_of: date
) -> Iterator[DatabaseTrace]:
    """Save a run, and whether it succeeded, around the code that does the work."""
    with sessions.begin() as session:
        run = RunRow(workflow=workflow, workflow_version=version, mode=mode, as_of=as_of)
        session.add(run)
    try:
        yield DatabaseTrace(sessions, run.id)
    except BaseException as error:
        _finish(sessions, run.id, "failed", f"{type(error).__name__}: {redact_text(str(error))}")
        raise
    _finish(sessions, run.id, "succeeded", None)


def _finish(sessions: sessionmaker[Session], run_id: UUID, status: str, error: str | None) -> None:
    with sessions.begin() as session:
        cost = session.scalar(select(func.sum(StepRow.cost_usd)).where(StepRow.run_id == run_id))
        session.execute(
            update(RunRow)
            .where(RunRow.id == run_id)
            .values(status=status, error=error, cost_usd=cost or Decimal(0), finished_at=func.now())
        )
