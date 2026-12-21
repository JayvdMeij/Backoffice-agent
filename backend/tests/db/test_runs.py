from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from draftline.core.db.runs import DatabaseTrace, recorded_run
from draftline.core.db.tables import RunRow, StepRow
from draftline.core.trace import StepRecord

pytestmark = pytest.mark.db

STEP = StepRecord(
    name="triage",
    status="succeeded",
    model="claude-opus-5-5",
    prompt="triage.v1",
    prompt_hash="abc",
    input_refs=["note-1"],
    input_hash="def",
    input_tokens=10,
    output_tokens=5,
    cost_usd=Decimal("0.000140"),
    duration_ms=12,
    output={"a": [1, None]},
)


def test_a_run_adds_up_its_steps(sessions: sessionmaker[Session]) -> None:
    with recorded_run(
        sessions, workflow="w", version="1", mode="mock", as_of=date(2026, 12, 21)
    ) as trace:
        trace.record(STEP)
        trace.record(STEP)

    with sessions() as session:
        run = session.scalars(select(RunRow)).one()
        steps = session.scalars(select(StepRow)).all()
    assert (run.status, run.cost_usd, run.error) == ("succeeded", Decimal("0.000280"), None)
    assert run.finished_at is not None
    assert run.as_of == date(2026, 12, 21)
    assert [step.output for step in steps] == [{"a": [1, None]}] * 2


def test_a_failed_run_keeps_its_steps_and_a_redacted_error(
    sessions: sessionmaker[Session],
) -> None:
    def work(trace: DatabaseTrace) -> None:
        trace.record(STEP)
        raise RuntimeError("could not reach anna@example.com")

    with (
        pytest.raises(RuntimeError),
        recorded_run(
            sessions, workflow="w", version="1", mode="live", as_of=date(2026, 12, 21)
        ) as trace,
    ):
        work(trace)

    with sessions() as session:
        run = session.scalars(select(RunRow)).one()
    assert (run.status, run.cost_usd) == ("failed", Decimal("0.000140"))
    assert run.error == "RuntimeError: could not reach [email]"
