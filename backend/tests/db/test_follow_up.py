from collections.abc import Callable
from datetime import date
from pathlib import Path
from uuid import UUID

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from draftline.core.approval import Actor, ApprovalQueue
from draftline.core.context import ActionContext
from draftline.core.db.runs import recorded_run
from draftline.core.db.tables import FollowUpRow
from draftline.core.drafts import ActionResult
from draftline.core.follow_up import follow_up
from draftline.workflows.example.schemas import MaintenanceNote, WorkOrder
from draftline.workflows.example.workflow import ExampleWorkflow

pytestmark = pytest.mark.db

DAY = date(2026, 12, 22)


class Followed(ExampleWorkflow):
    """The example, with a result that lives on somewhere else."""

    state: str | None = "New"

    def follow_up(self, result: ActionResult) -> str | None:
        if self.state == "broken":
            raise ConnectionError("the CRM is down")
        return self.state


@pytest.fixture
def submit(sessions: sessionmaker[Session], tmp_path: Path) -> Callable[..., UUID]:
    def make(*, approved: bool = True) -> UUID:
        workflow, queue = Followed(), ApprovalQueue(sessions)
        with recorded_run(
            sessions, workflow=workflow.name, version="1", mode="mock", as_of=DAY, input_hash="x"
        ) as trace:
            draft = WorkOrder(summary="s", urgency="low", site="x", pump_id="P-1", missing=[])
            note = MaintenanceNote(reference="n", text="note")
            draft_id = queue.submit(trace.run_id, workflow, note, draft)
        if approved:
            queue.approve(draft_id, Actor("rita", "reviewer"), workflow)
            queue.execute(draft_id, workflow, ActionContext(as_of=DAY, outbox=tmp_path))
        return draft_id

    return make


def states(sessions: sessionmaker[Session]) -> list[str]:
    with sessions() as session:
        return list(session.scalars(select(FollowUpRow.state).order_by(FollowUpRow.id)))


def test_only_a_change_is_saved(
    submit: Callable[..., UUID], sessions: sessionmaker[Session]
) -> None:
    submit()
    workflow = Followed()
    changed = []
    for state in ("New", "New", "Won", "New"):
        workflow.state = state
        changed.append(follow_up(workflow, sessions).changed)

    assert changed == [1, 0, 1, 1]
    assert states(sessions) == ["New", "Won", "New"]


def test_a_draft_that_was_not_carried_out_is_left_alone(
    submit: Callable[..., UUID], sessions: sessionmaker[Session]
) -> None:
    submit(approved=False)

    assert follow_up(Followed(), sessions).checked == 0


def test_a_result_without_a_state_is_skipped(
    submit: Callable[..., UUID], sessions: sessionmaker[Session]
) -> None:
    submit()
    workflow = Followed()
    workflow.state = None

    assert follow_up(workflow, sessions).checked == 0
    assert states(sessions) == []


def test_an_error_is_not_saved_as_a_state(
    submit: Callable[..., UUID], sessions: sessionmaker[Session]
) -> None:
    submit()
    workflow = Followed()
    workflow.state = "broken"

    with pytest.raises(ConnectionError):
        follow_up(workflow, sessions)
    assert states(sessions) == []
