"""One unattended round of a workflow: only new input, within a limit per day and month.

See docs/adr/0014-daily-job.md.
"""

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy import Engine, func, not_, or_, select, text, update
from sqlalchemy.orm import Session, sessionmaker

from draftline.core.context import RunContext
from draftline.core.db.connection import session_factory
from draftline.core.db.tables import BatchRow, RunRow, StepRow
from draftline.core.drafts import input_hash
from draftline.core.llm.budget import Budget
from draftline.core.llm.client import LlmClient
from draftline.core.llm.errors import AccountError, BudgetExceededError
from draftline.core.llm.request import Backend
from draftline.core.logs import log_context
from draftline.core.redaction import redact_text
from draftline.core.runner import prepare_draft
from draftline.core.trace import MemoryTrace
from draftline.core.workflow import AnyWorkflow

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 3
_LOCK = 7_310_201  # Any number, as long as nothing else in this database uses it.
# These say nothing about the input, so they do not count as an attempt.
_NOT_THE_INPUT = (BudgetExceededError, AccountError)


class AlreadyRunningError(Exception):
    """Another round is still busy."""


@dataclass(frozen=True, slots=True)
class Limits:
    """What the rounds together may do."""

    per_day_usd: Decimal
    per_month_usd: Decimal
    new_inputs: int


@dataclass(slots=True)
class BatchResult:
    """What happened in one round."""

    prepared: int = 0
    skipped: int = 0
    failed: int = 0
    error: str | None = None
    """Why the round stopped early. None when it reached the end."""

    @property
    def status(self) -> Literal["succeeded", "failed"]:
        """A round that skips or fails one input still did its work."""
        return "failed" if self.error else "succeeded"


def run_batch(
    workflow: AnyWorkflow,
    *,
    engine: Engine,
    backend: Backend,
    model: str,
    mode: Literal["mock", "live"],
    limits: Limits,
    now: datetime,
) -> BatchResult:
    """Prepare drafts for new input. One bad input does not stop the others."""
    sessions = session_factory(engine)
    result = BatchResult()
    with _only_one(engine), _recorded_batch(sessions, workflow.name, result):
        budget = Budget(_left(sessions, limits, now))
        ctx = RunContext(
            as_of=now.date(), llm=LlmClient(backend, model, budget, trace=MemoryTrace())
        )
        for item in workflow.fetch_inputs(ctx):
            if _is_done(sessions, workflow.name, mode, input_hash(item)):
                result.skipped += 1
                continue
            _prepare(
                workflow,
                item,
                result,
                sessions=sessions,
                backend=backend,
                model=model,
                budget=budget,
                mode=mode,
                now=now,
            )
            if result.prepared + result.failed >= limits.new_inputs:
                break
    return result


def _prepare(
    workflow: AnyWorkflow,
    item: BaseModel,
    result: BatchResult,
    *,
    sessions: sessionmaker[Session],
    backend: Backend,
    model: str,
    budget: Budget,
    mode: Literal["mock", "live"],
    now: datetime,
) -> None:
    try:
        prepare_draft(
            workflow,
            item,
            sessions=sessions,
            backend=backend,
            model=model,
            budget=budget,
            mode=mode,
            as_of=now.date(),
        )
    except _NOT_THE_INPUT:
        raise  # The next input would fail in the same way.
    except Exception:
        result.failed += 1  # The run is saved and logged with its error.
    else:
        result.prepared += 1


@contextmanager
def _only_one(engine: Engine) -> Iterator[None]:
    """Hold a lock in the database. It disappears by itself when this process dies."""
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        if not connection.scalar(text("SELECT pg_try_advisory_lock(:key)"), {"key": _LOCK}):
            raise AlreadyRunningError("another round is still busy")
        try:
            yield
        finally:
            connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": _LOCK})


@contextmanager
def _recorded_batch(
    sessions: sessionmaker[Session], workflow: str, result: BatchResult
) -> Iterator[None]:
    """Save the round, also when looking for input fails and there is no run to look at."""
    with sessions.begin() as session:
        row = BatchRow(workflow=workflow)
        session.add(row)
    with log_context(batch_id=row.id):
        try:
            yield
        except Exception as error:
            result.error = f"{type(error).__name__}: {redact_text(str(error))}"
            event = "budget_reached" if isinstance(error, BudgetExceededError) else "batch_failed"
            logger.error("The round stopped: %s", result.error, extra={"event": event})
        except BaseException as error:
            result.error = type(error).__name__
            _finish(sessions, row.id, result)
            raise
        _finish(sessions, row.id, result)
        logger.info(
            "Round %s: %d prepared, %d failed, %d done before",
            result.status,
            result.prepared,
            result.failed,
            result.skipped,
            extra={"event": "batch_finished"} if result.status == "succeeded" else {},
        )


def _finish(sessions: sessionmaker[Session], batch_id: UUID, result: BatchResult) -> None:
    with sessions.begin() as session:
        session.execute(
            update(BatchRow)
            .where(BatchRow.id == batch_id)
            .values(
                status=result.status,
                prepared=result.prepared,
                skipped=result.skipped,
                failed=result.failed,
                error=result.error,
                finished_at=func.now(),
            )
        )


def _is_done(sessions: sessionmaker[Session], workflow: str, mode: str, key: str) -> bool:
    """Tell whether this input succeeded before, or was tried often enough.

    A run that never finished counts as an attempt: this input may be what stops the process.
    """
    runs = select(func.count()).where(
        RunRow.workflow == workflow, RunRow.mode == mode, RunRow.input_hash == key
    )
    not_our_input = or_(*(RunRow.error.startswith(kind.__name__) for kind in _NOT_THE_INPUT))
    with sessions() as session:
        if session.scalar(runs.where(RunRow.status == "succeeded")):
            return True
        tried = runs.where(or_(RunRow.error.is_(None), not_(not_our_input)))
        return (session.scalar(tried) or 0) >= MAX_ATTEMPTS


def _left(sessions: sessionmaker[Session], limits: Limits, now: datetime) -> Decimal:
    """Return what may still be spent. Days and months are in UTC."""
    day = now.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    left = min(
        limits.per_day_usd - _spent(sessions, day),
        limits.per_month_usd - _spent(sessions, day.replace(day=1)),
    )
    if left <= 0:
        raise BudgetExceededError("the limit for this day or month is reached")
    return left


def _spent(sessions: sessionmaker[Session], since: datetime) -> Decimal:
    """Add up the steps, because a run that stopped halfway has no total."""
    query = (
        select(func.sum(StepRow.cost_usd))
        .join(RunRow, RunRow.id == StepRow.run_id)
        .where(RunRow.mode == "live", StepRow.created_at >= since)
    )
    with sessions() as session:
        return session.scalar(query) or Decimal(0)
