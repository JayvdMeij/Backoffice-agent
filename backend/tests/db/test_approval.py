"""Attack every layer that keeps an unapproved draft from being carried out."""

import threading
from collections.abc import Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from uuid import UUID, uuid4

import pytest
from pydantic import BaseModel
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from draftline.core.approval import MAX_EDITED_TEXT, Actor, ApprovalError, ApprovalQueue
from draftline.core.context import ActionContext, RunContext
from draftline.core.db.tables import DraftRow, ExecutionRow, RunRow
from draftline.core.drafts import (
    ActionResult,
    ApprovedDraft,
    DraftView,
    EditableText,
    SourceText,
)
from draftline.core.evals.cases import CaseInput, CorrectionField, EvalCase, RightAnswer
from draftline.core.evals.scoring import Score

pytestmark = pytest.mark.db

REVIEWER = Actor("rita", "reviewer")
CONTEXT = ActionContext(as_of=date(2026, 12, 21), outbox=Path("unused"))


class Letter(BaseModel):
    body: str
    price: float = 1.0


class Mailer:
    """Counts how often it really acts."""

    name = "mailer"
    version = "1"
    input_model = Letter
    draft_model = Letter

    def __init__(self, error: Exception | None = None) -> None:
        self.sent: list[ApprovedDraft[Letter]] = []
        self._error = error

    def fetch_inputs(self, ctx: RunContext) -> Iterable[Letter]:
        return []

    def run(self, item: Letter, ctx: RunContext) -> Letter:
        return item

    def sources(self, item: Letter) -> list[SourceText]:
        return [SourceText(id="body", text=item.body)]

    def to_view(self, draft: Letter) -> DraftView:
        return DraftView(title="Letter", summary=draft.body)

    def execute(self, approved: ApprovedDraft[Letter], ctx: ActionContext) -> ActionResult:
        self.sent.append(approved)
        if self._error:
            raise self._error
        return ActionResult(summary="sent")

    correction_fields: list[CorrectionField] = []  # noqa: RUF012

    def right_answer(self, correction: Mapping[str, list[str]]) -> RightAnswer:
        raise NotImplementedError

    def case_input(self, item: Letter) -> CaseInput:
        raise NotImplementedError

    def score(self, case: EvalCase, draft: Letter) -> list[Score]:
        return []


class EditableMailer(Mailer):
    """Lets the reviewer change the body."""

    def to_view(self, draft: Letter) -> DraftView:
        view = super().to_view(draft)
        return view.model_copy(update={"editable": EditableText(label="Body", text=draft.body)})

    def with_text(self, draft: Letter, text: str) -> Letter:
        return draft.model_copy(update={"body": text})


@pytest.fixture
def queue(sessions: sessionmaker[Session]) -> ApprovalQueue:
    return ApprovalQueue(sessions)


@pytest.fixture
def draft_id(sessions: sessionmaker[Session], queue: ApprovalQueue) -> UUID:
    with sessions.begin() as session:
        run = RunRow(workflow="mailer", workflow_version="1", mode="mock", as_of=CONTEXT.as_of)
        session.add(run)
    return queue.submit(run.id, Mailer(), Letter(body="Hallo é"), Letter(body="Hallo é"))


@pytest.fixture
def editable_id(sessions: sessionmaker[Session], queue: ApprovalQueue) -> UUID:
    with sessions.begin() as session:
        run = RunRow(workflow="mailer", workflow_version="1", mode="mock", as_of=CONTEXT.as_of)
        session.add(run)
    letter = Letter(body="Hello", price=2.0)
    return queue.submit(run.id, EditableMailer(), letter, letter)


def sql(sessions: sessionmaker[Session], statement: str, **values: object) -> None:
    with sessions.begin() as session:
        session.execute(text(statement), values)


def test_an_approved_draft_is_carried_out_once(queue: ApprovalQueue, draft_id: UUID) -> None:
    mailer = Mailer()
    queue.approve(draft_id, REVIEWER, Mailer())

    assert queue.execute(draft_id, mailer, CONTEXT).summary == "sent"

    [approved] = mailer.sent
    assert (approved.draft, approved.approved_by) == (Letter(body="Hallo é"), "rita")
    with pytest.raises(ApprovalError, match="already carried out"):
        queue.execute(draft_id, mailer, CONTEXT)
    assert len(mailer.sent) == 1


def test_a_pending_draft_is_not_carried_out(queue: ApprovalQueue, draft_id: UUID) -> None:
    mailer = Mailer()

    with pytest.raises(ApprovalError, match="is pending"):
        queue.execute(draft_id, mailer, CONTEXT)

    assert mailer.sent == []


def test_a_rejected_draft_is_not_carried_out_or_approved_later(
    queue: ApprovalQueue, draft_id: UUID
) -> None:
    mailer = Mailer()
    queue.reject(draft_id, REVIEWER, " wrong price ")

    with pytest.raises(ApprovalError, match="is rejected"):
        queue.execute(draft_id, mailer, CONTEXT)
    with pytest.raises(ApprovalError, match="already rejected"):
        queue.approve(draft_id, REVIEWER, Mailer())

    assert mailer.sent == []


def test_only_a_reviewer_can_decide(queue: ApprovalQueue, draft_id: UUID) -> None:
    viewer = Actor("vic", "viewer")

    with pytest.raises(ApprovalError, match="only a reviewer"):
        queue.approve(draft_id, viewer, Mailer())
    with pytest.raises(ApprovalError, match="only a reviewer"):
        queue.reject(draft_id, viewer, "no")
    with pytest.raises(ApprovalError, match="needs a user"):
        queue.approve(draft_id, Actor(" ", "reviewer"), Mailer())


def test_a_rejection_needs_a_reason(
    queue: ApprovalQueue, sessions: sessionmaker[Session], draft_id: UUID
) -> None:
    with pytest.raises(ApprovalError, match="needs a reason"):
        queue.reject(draft_id, REVIEWER, "  ")
    with pytest.raises(IntegrityError, match="rejection_has_reason"):
        sql(
            sessions,
            "UPDATE drafts SET status='rejected', decided_by='rita', decided_at=now(), reason=' '",
        )


def test_a_draft_of_another_workflow_or_an_unknown_draft_is_refused(
    queue: ApprovalQueue, draft_id: UUID
) -> None:
    other = Mailer()
    other.name = "other"
    queue.approve(draft_id, REVIEWER, Mailer())

    with pytest.raises(ApprovalError, match="belongs to workflow"):
        queue.execute(draft_id, other, CONTEXT)
    with pytest.raises(ApprovalError, match="no draft"):
        queue.execute(uuid4(), other, CONTEXT)


def test_a_failed_action_is_recorded_and_not_repeated(
    queue: ApprovalQueue, sessions: sessionmaker[Session], draft_id: UUID
) -> None:
    mailer = Mailer(error=RuntimeError("no route to anna@example.com"))
    queue.approve(draft_id, REVIEWER, Mailer())

    with pytest.raises(RuntimeError):
        queue.execute(draft_id, mailer, CONTEXT)
    with pytest.raises(ApprovalError, match="already carried out"):
        queue.execute(draft_id, mailer, CONTEXT)

    with sessions() as session:
        row = session.scalars(select(ExecutionRow)).one()
    assert (row.status, row.error) == ("failed", "RuntimeError: no route to [email]")


def test_two_people_at_once_carry_it_out_once(queue: ApprovalQueue, draft_id: UUID) -> None:
    mailer = Mailer()
    barrier = threading.Barrier(6)
    queue.approve(draft_id, REVIEWER, Mailer())

    def attempt(_: int) -> bool:
        barrier.wait(timeout=10)
        try:
            queue.execute(draft_id, mailer, CONTEXT)
        except ApprovalError:
            return False
        return True

    with ThreadPoolExecutor(6) as pool:
        results = list(pool.map(attempt, range(6)))

    assert results.count(True) == 1
    assert len(mailer.sent) == 1


def test_an_approval_cannot_be_forged_in_code() -> None:
    with pytest.raises(PermissionError):
        ApprovedDraft(uuid4(), Letter(body="x"), "rita", object())


@pytest.mark.parametrize("status", ["pending", "rejected"])
def test_the_database_refuses_an_execution_without_approval(
    queue: ApprovalQueue, sessions: sessionmaker[Session], draft_id: UUID, status: str
) -> None:
    if status == "rejected":
        queue.reject(draft_id, REVIEWER, "no")

    with pytest.raises(DBAPIError, match="is not approved"), sessions.begin() as session:
        session.add(ExecutionRow(draft_id=draft_id))


@pytest.mark.parametrize(
    ("statement", "message"),
    [
        ('UPDATE drafts SET payload = \'{"body": "evil"}\'', "cannot change"),
        ("UPDATE drafts SET payload_hash = 'x'", "cannot change"),
        ("UPDATE drafts SET workflow = 'other'", "cannot change"),
        ("UPDATE drafts SET sources = '[]'", "cannot change"),
        ("UPDATE drafts SET view = '{}'", "cannot change"),
        ("UPDATE drafts SET input = NULL", "cannot change"),
        ("UPDATE drafts SET status = 'approved'", "only an active reviewer"),
        ("UPDATE drafts SET status = 'approved', decided_by = 'rita'", "decision_complete"),
    ],
)
def test_the_database_protects_a_pending_draft(
    sessions: sessionmaker[Session], draft_id: UUID, statement: str, message: str
) -> None:
    with pytest.raises(DBAPIError, match=message):
        sql(sessions, statement)


@pytest.mark.parametrize(
    "statement",
    [
        'UPDATE drafts SET payload = \'{"body": "evil"}\'',
        "UPDATE drafts SET decided_by = 'someone else'",
        "UPDATE drafts SET status = 'pending', decided_by = NULL, decided_at = NULL",
        "DELETE FROM drafts",
    ],
)
def test_the_database_keeps_a_decision_final(
    queue: ApprovalQueue, sessions: sessionmaker[Session], draft_id: UUID, statement: str
) -> None:
    queue.approve(draft_id, REVIEWER, Mailer())

    with pytest.raises(DBAPIError, match="is final"):
        sql(sessions, statement)


def test_the_database_refuses_a_draft_that_starts_approved(
    sessions: sessionmaker[Session], draft_id: UUID
) -> None:
    with pytest.raises(DBAPIError, match="must be pending"):
        sql(
            sessions,
            "INSERT INTO drafts (id, run_id, workflow, workflow_version, payload, payload_hash,"
            " status, decided_by, decided_at)"
            " SELECT :id, run_id, workflow, workflow_version, payload, payload_hash,"
            " 'approved', 'x', now() FROM drafts",
            id=uuid4(),
        )


def test_the_database_keeps_an_execution(
    queue: ApprovalQueue, sessions: sessionmaker[Session], draft_id: UUID
) -> None:
    queue.approve(draft_id, REVIEWER, Mailer())
    queue.execute(draft_id, Mailer(), CONTEXT)

    with pytest.raises(DBAPIError, match="cannot be deleted"):
        sql(sessions, "DELETE FROM executions")
    with pytest.raises(DBAPIError, match="cannot change"):
        sql(sessions, "UPDATE executions SET status = 'started'")


def test_a_payload_changed_with_triggers_off_fails_the_hash_check(
    queue: ApprovalQueue, sessions: sessionmaker[Session], draft_id: UUID
) -> None:
    mailer = Mailer()
    queue.approve(draft_id, REVIEWER, Mailer())
    with sessions.begin() as session:
        session.execute(text("SET LOCAL session_replication_role = replica"))
        session.execute(text('UPDATE drafts SET payload = \'{"body": "evil", "price": 1.0}\''))

    with pytest.raises(ApprovalError, match="does not match its hash"):
        queue.execute(draft_id, mailer, CONTEXT)

    assert mailer.sent == []


@pytest.mark.parametrize("who", ["vic", "nobody"])
def test_the_database_refuses_a_decision_by_someone_else(
    sessions: sessionmaker[Session], draft_id: UUID, who: str
) -> None:
    with pytest.raises(DBAPIError, match="only an active reviewer"):
        sql(
            sessions,
            "UPDATE drafts SET status = 'approved', decided_by = :who, decided_at = now()",
            who=who,
        )


def test_the_database_refuses_a_decision_by_a_disabled_reviewer(
    queue: ApprovalQueue, sessions: sessionmaker[Session], draft_id: UUID
) -> None:
    sql(sessions, "UPDATE users SET active = false")

    with pytest.raises(DBAPIError, match="only an active reviewer"):
        queue.approve(draft_id, REVIEWER, Mailer())


def test_a_changed_text_is_carried_out_and_the_original_is_kept(
    queue: ApprovalQueue, sessions: sessionmaker[Session], editable_id: UUID
) -> None:
    mailer = EditableMailer()
    queue.approve(editable_id, REVIEWER, mailer, " Hello\r\nthere ")

    queue.execute(editable_id, mailer, CONTEXT)

    assert mailer.sent[0].draft == Letter(body="Hello\nthere", price=2.0)
    with sessions() as session:
        row = session.get_one(DraftRow, editable_id)
        assert (row.payload["body"], row.edited_text) == ("Hello", "Hello\nthere")


@pytest.mark.parametrize("text", [None, "Hello", "  Hello\n"])
def test_the_same_text_is_not_a_change(
    queue: ApprovalQueue, sessions: sessionmaker[Session], editable_id: UUID, text: str | None
) -> None:
    queue.approve(editable_id, REVIEWER, EditableMailer(), text)

    with sessions() as session:
        assert session.get_one(DraftRow, editable_id).edited_text is None


@pytest.mark.parametrize("text", ["", " \n ", "a\x00b", "x" * (MAX_EDITED_TEXT + 1)])
def test_an_unusable_text_is_refused_and_nothing_is_decided(
    queue: ApprovalQueue, sessions: sessionmaker[Session], editable_id: UUID, text: str
) -> None:
    with pytest.raises(ApprovalError, match="changed text"):
        queue.approve(editable_id, REVIEWER, EditableMailer(), text)

    with sessions() as session:
        assert session.get_one(DraftRow, editable_id).status == "pending"


def test_only_a_draft_that_offers_it_can_be_changed(
    queue: ApprovalQueue, draft_id: UUID, editable_id: UUID
) -> None:
    """The first draft shows no text to change, and the second workflow cannot use one."""
    for draft, workflow in ((draft_id, EditableMailer()), (editable_id, Mailer())):
        with pytest.raises(ApprovalError, match="cannot be changed"):
            queue.approve(draft, REVIEWER, workflow, "Other")


def test_a_viewer_cannot_change_a_text(queue: ApprovalQueue, editable_id: UUID) -> None:
    with pytest.raises(ApprovalError, match="only a reviewer"):
        queue.approve(editable_id, Actor("vic", "viewer"), EditableMailer(), "Other")


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE drafts SET edited_text = 'evil'",
        "UPDATE drafts SET edited_text = 'evil', status = 'rejected', reason = 'no',"
        " decided_by = 'rita', decided_at = now()",
        "UPDATE drafts SET edited_text = ' ', status = 'approved',"
        " decided_by = 'rita', decided_at = now()",
    ],
)
def test_the_database_only_takes_a_changed_text_with_an_approval(
    sessions: sessionmaker[Session], draft_id: UUID, statement: str
) -> None:
    with pytest.raises(IntegrityError, match="edited_when_approved"):
        sql(sessions, statement)


def test_the_database_keeps_a_changed_text_final(
    queue: ApprovalQueue, sessions: sessionmaker[Session], editable_id: UUID
) -> None:
    queue.approve(editable_id, REVIEWER, EditableMailer(), "Other")

    with pytest.raises(DBAPIError, match="is final"):
        sql(sessions, "UPDATE drafts SET edited_text = 'evil'")
