"""Run a workflow for real: every result becomes a draft that waits for approval."""

from datetime import date
from typing import Literal
from uuid import UUID

from pydantic import BaseModel
from sqlalchemy.orm import Session, sessionmaker

from draftline.core.approval import ApprovalQueue
from draftline.core.context import RunContext
from draftline.core.db.runs import recorded_run
from draftline.core.drafts import input_hash
from draftline.core.llm.budget import Budget
from draftline.core.llm.client import LlmClient
from draftline.core.llm.request import Backend
from draftline.core.workflow import AnyWorkflow


def prepare_draft(
    workflow: AnyWorkflow,
    item: BaseModel,
    *,
    sessions: sessionmaker[Session],
    backend: Backend,
    model: str,
    budget: Budget,
    mode: Literal["mock", "live"],
    as_of: date,
) -> UUID:
    """Run the workflow on one input and put the draft in the approval queue."""
    with recorded_run(
        sessions,
        workflow=workflow.name,
        version=workflow.version,
        mode=mode,
        as_of=as_of,
        input_hash=input_hash(item),
    ) as trace:
        ctx = RunContext(as_of=as_of, llm=LlmClient(backend, model, budget, trace))
        draft = workflow.run(item, ctx)
        return ApprovalQueue(sessions).submit(trace.run_id, workflow, item, draft)
