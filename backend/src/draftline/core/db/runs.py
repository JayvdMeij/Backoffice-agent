"""Store runs and their steps."""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import date
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session, sessionmaker

from draftline.core.db.tables import RunRow, StepRow
from draftline.core.logs import log_context
from draftline.core.redaction import redact_text
from draftline.core.trace import StepRecord

logger = logging.getLogger(__name__)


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
    sessions: sessionmaker[Session],
    *,
    workflow: str,
    version: str,
    mode: str,
    as_of: date,
    input_hash: str | None = None,
) -> Iterator[DatabaseTrace]:
    """Save a run, and whether it succeeded, around the code that does the work."""
    with sessions.begin() as session:
        run = RunRow(
            workflow=workflow,
            workflow_version=version,
            mode=mode,
            as_of=as_of,
            input_hash=input_hash,
        )
        session.add(run)
    with log_context(run_id=run.id):
        try:
            yield DatabaseTrace(sessions, run.id)
        except BaseException as error:
            message = f"{type(error).__name__}: {redact_text(str(error))}"
            _finish(sessions, run.id, "failed", message)
            logger.error("The run failed: %s", message, extra={"event": "run_failed"})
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
