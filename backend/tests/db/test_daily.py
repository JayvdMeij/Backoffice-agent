import logging
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from sqlalchemy import Engine, select, text, update
from sqlalchemy.orm import Session, sessionmaker

from draftline.core.context import RunContext
from draftline.core.daily import AlreadyRunningError, BatchResult, Limits, run_batch
from draftline.core.db.tables import BatchRow, DraftRow, RunRow, StepRow
from draftline.core.llm.errors import AccountError
from draftline.core.llm.request import LlmReply, LlmRequest
from draftline.workflows.example.schemas import MaintenanceNote, WorkOrder
from draftline.workflows.example.workflow import ExampleWorkflow
from tests.fakes import FakeBackend, reply

pytestmark = pytest.mark.db

NOW = datetime.now(UTC)
GOOD = WorkOrder(summary="s", urgency="low", site="x", pump_id="P-1", missing=[]).model_dump_json()
Fetch = Callable[[], Iterator[str]]


class Notes(ExampleWorkflow):
    """The example, with a source of new notes."""

    def __init__(self, fetch: Fetch) -> None:
        self._fetch = fetch

    def fetch_inputs(self, ctx: RunContext) -> Iterator[MaintenanceNote]:
        for name in self._fetch():
            yield MaintenanceNote(reference=name, text=f"note {name}")


def answer(request: LlmRequest) -> LlmReply:
    """Fail for a note with "bad" in its name."""
    # 1000 tokens out cost $0.01.
    return reply("nonsense" if "bad" in request.user else GOOD, tokens=(0, 1000))


@pytest.fixture
def start(engine: Engine, sessions: sessionmaker[Session]) -> Callable[..., BatchResult]:
    def run(
        *names: str,
        fetch: Fetch | None = None,
        backend: FakeBackend | None = None,
        day: str = "1",
        month: str = "2",
        limit: int = 5,
        now: datetime = NOW,
    ) -> BatchResult:
        return run_batch(
            Notes(fetch or (lambda: iter(names))),
            engine=engine,
            backend=backend or FakeBackend(answer, costs_money=True),
            model="claude-sonnet-5-5",
            mode="live",
            limits=Limits(Decimal(day), Decimal(month), limit),
            now=now,
        )

    return run


Start = Callable[..., BatchResult]


def test_the_same_input_is_done_once(start: Start, sessions: sessionmaker[Session]) -> None:
    assert start("a", "b").prepared == 2

    second = start("c", "a", "b")

    assert (second.prepared, second.skipped) == (1, 2)
    with sessions() as session:
        assert len(session.scalars(select(DraftRow)).all()) == 3


def test_input_that_was_done_does_not_use_up_the_limit(start: Start) -> None:
    start("a", "b", limit=2)

    assert start("a", "b", "c", "d", "e", limit=2).prepared == 2


def test_one_bad_input_does_not_stop_the_others_and_is_tried_three_times(start: Start) -> None:
    results = [start("bad", f"good-{day}") for day in range(4)]

    assert [result.failed for result in results] == [1, 1, 1, 0]
    assert [result.prepared for result in results] == [1, 1, 1, 1]
    assert {result.status for result in results} == {"succeeded"}


def test_a_failure_while_looking_is_saved(
    start: Start, sessions: sessionmaker[Session], caplog: pytest.LogCaptureFixture
) -> None:
    def broken() -> Iterator[str]:
        yield "a"
        raise RuntimeError("no answer, ask anna@example.com")

    result = start(fetch=broken)

    assert (result.status, result.prepared) == ("failed", 1)
    with sessions() as session:
        batch = session.scalars(select(BatchRow)).one()
    assert (batch.status, batch.prepared) == ("failed", 1)
    assert batch.error == "RuntimeError: no answer, ask [email]"
    assert batch.finished_at is not None
    assert events(caplog) == ["batch_failed"]


def test_the_limit_of_the_day_stops_the_round(
    start: Start, caplog: pytest.LogCaptureFixture
) -> None:
    # A call reserves about $0.02, so the third one does not fit.
    result = start("a", "b", "c", "d", day="0.035")

    assert (result.prepared, result.status) == (2, "failed")
    assert events(caplog) == ["run_failed", "budget_reached"]
    assert start("c", day="0.02").prepared == 0, "the next round knows what was spent"
    assert start("c", "d").prepared == 2, "reaching the limit is not an attempt"


def test_the_limit_of_the_month_counts_earlier_days(
    start: Start, sessions: sessionmaker[Session]
) -> None:
    middle = NOW.replace(day=15, hour=12)
    start("a", now=middle)
    with sessions.begin() as session:
        session.execute(update(StepRow).values(created_at=middle - timedelta(days=3)))

    assert start("b", day="0.03", month="0.01", now=middle).prepared == 0
    assert start("b", day="0.03", month="2", now=middle).prepared == 1


def test_mock_runs_do_not_count(start: Start, sessions: sessionmaker[Session]) -> None:
    start("a")
    with sessions.begin() as session:
        session.execute(update(RunRow).values(mode="mock"))

    assert start("a", day="0.03").prepared == 1


def test_an_account_problem_stops_the_round_and_is_not_an_attempt(start: Start) -> None:
    def refuse(_: LlmRequest) -> LlmReply:
        raise AccountError("no credit left")

    backend = FakeBackend(refuse, costs_money=True)
    for _ in range(4):
        assert start("a", "b", backend=backend).error == "AccountError: no credit left"

    assert len(backend.requests) == 4
    assert start("a", "b").prepared == 2


def test_two_rounds_at_once_are_refused(start: Start) -> None:
    def overlapping() -> Iterator[str]:
        with pytest.raises(AlreadyRunningError):
            start("a")
        yield "b"

    assert start(fetch=overlapping).prepared == 1
    assert start("c").prepared == 1, "the lock is released"


def test_a_run_that_never_finished_is_an_attempt(
    start: Start, sessions: sessionmaker[Session]
) -> None:
    for _ in range(3):
        start("bad")
    with sessions.begin() as session:
        session.execute(update(RunRow).values(status="running", error=None))

    assert start("bad").skipped == 1


def test_the_migration_and_the_code_make_the_same_hash(
    start: Start, engine: Engine, sessions: sessionmaker[Session]
) -> None:
    """The migration hashes the input as Postgres returns it."""
    from draftline.core.drafts import payload_hash

    start("a")

    with sessions() as session:
        draft = session.scalars(select(DraftRow)).one()
        run = session.scalars(select(RunRow)).one()
    assert draft.input is not None
    assert payload_hash(draft.input) == run.input_hash
    with engine.connect() as connection:
        assert (
            connection.scalar(text("SELECT count(*) FROM pg_locks WHERE locktype='advisory'")) == 0
        )


def events(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        event
        for record in caplog.records
        if record.levelno >= logging.ERROR and (event := getattr(record, "event", None))
    ]
