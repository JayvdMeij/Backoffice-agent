"""Fill the public demo with fixed drafts. It needs no API key and calls no model."""

import secrets
from decimal import Decimal
from pathlib import Path
from typing import Literal
from uuid import UUID

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from draftline.core.approval import Actor, ApprovalQueue
from draftline.core.auth import Accounts
from draftline.core.config import Settings
from draftline.core.context import ActionContext
from draftline.core.db.tables import DraftRow, RunRow, UserRow
from draftline.core.drafts import input_hash
from draftline.core.evals.cases import EvalCase, load_cases
from draftline.core.llm.budget import Budget
from draftline.core.llm.replay import ReplayBackend
from draftline.core.models import StrictModel
from draftline.core.runner import prepare_draft
from draftline.core.workflow import get_workflow

DEMO_USER = "demo"
_REVIEWER = "example-reviewer"


class DemoDraft(StrictModel):
    """One draft in the demo, made from an eval case."""

    workflow: str
    case: str
    decision: Literal["approved", "rejected"] | None = None
    reason: str = ""


def load_plan(path: Path) -> list[DemoDraft]:
    """Read which drafts the demo shows."""
    return [
        DemoDraft.model_validate(item) for item in yaml.safe_load(path.read_text(encoding="utf-8"))
    ]


def draft_from_case(
    workflow_name: str, case_id: str, sessions: sessionmaker[Session], settings: Settings
) -> UUID:
    """Run an eval case with its recorded answer and put the draft in the queue."""
    workflow = get_workflow(workflow_name)
    case = _case(settings, workflow_name, case_id)
    return prepare_draft(
        workflow,
        workflow.input_model.model_validate(case.input),
        sessions=sessions,
        backend=ReplayBackend(settings.evals_dir / workflow_name / "recordings"),
        model=settings.model,
        budget=Budget(Decimal(0)),
        mode="mock",
        as_of=case.as_of,
    )


def seed(sessions: sessionmaker[Session], settings: Settings) -> int:
    """Make the drafts that are not there yet, and return how many. Safe to repeat."""
    accounts = Accounts(sessions)
    plan = load_plan(settings.fixtures_dir / "demo.yaml")
    with sessions() as session:
        names = {*session.scalars(select(UserRow.username))}
    # Nobody knows these passwords. The demo account signs in with a button.
    if _REVIEWER not in names:
        accounts.add(_REVIEWER, secrets.token_urlsafe(32), "reviewer")
    accounts.enable(_REVIEWER)
    try:
        made = [_seed_one(item, sessions, settings) for item in plan]
    finally:
        accounts.disable(_REVIEWER)  # Nobody can decide in the demo.
    if DEMO_USER not in names:
        accounts.add(DEMO_USER, secrets.token_urlsafe(32), "viewer")
    return sum(made)


def _seed_one(item: DemoDraft, sessions: sessionmaker[Session], settings: Settings) -> bool:
    workflow = get_workflow(item.workflow)
    case = _case(settings, item.workflow, item.case)
    key = input_hash(workflow.input_model.model_validate(case.input))
    with sessions() as session:
        found = session.execute(
            select(DraftRow.id, DraftRow.status)
            .join(RunRow, RunRow.id == DraftRow.run_id)
            .where(RunRow.workflow == item.workflow, RunRow.input_hash == key)
        ).first()
    draft_id, status = found or (
        draft_from_case(item.workflow, item.case, sessions, settings),
        "pending",
    )
    if status == "pending" and item.decision:
        queue = ApprovalQueue(sessions)
        reviewer = Actor(_REVIEWER, "reviewer")
        if item.decision == "rejected":
            queue.reject(draft_id, reviewer, item.reason)
        else:
            queue.approve(draft_id, reviewer, workflow)
            queue.execute(
                draft_id, workflow, ActionContext(as_of=case.as_of, outbox=settings.outbox_dir)
            )
    return found is None


def _case(settings: Settings, workflow: str, case_id: str) -> EvalCase:
    cases = load_cases(settings.evals_dir / workflow / "cases")
    return next(case for case in cases if case.id == case_id)
