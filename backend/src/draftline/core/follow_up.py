"""Look at what became of approved drafts in another system, and save what changed.

See docs/adr/0016-follow-up.md.
"""

import logging
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from draftline.core.db.tables import DraftRow, ExecutionRow, FollowUpRow
from draftline.core.drafts import ActionResult
from draftline.core.logs import log_context
from draftline.core.workflow import FollowsUp

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class FollowUpResult:
    """How many results were looked at, and how many were different."""

    checked: int = 0
    changed: int = 0


def follow_up(workflow: FollowsUp, sessions: sessionmaker[Session]) -> FollowUpResult:
    """Ask for the state of every result. An error stops the round, and nothing is lost."""
    done = FollowUpResult()
    with sessions() as session:
        rows = session.execute(
            select(ExecutionRow.draft_id, ExecutionRow.result)
            .join(DraftRow, DraftRow.id == ExecutionRow.draft_id)
            .where(DraftRow.workflow == workflow.name, ExecutionRow.status == "succeeded")
            .order_by(ExecutionRow.started_at)
        ).all()
    for draft_id, result in rows:
        with log_context(draft_id=draft_id):
            state = workflow.follow_up(ActionResult.model_validate(result))
            if state is None:
                continue
            done.checked += 1
            with sessions.begin() as session:
                last = session.scalar(
                    select(FollowUpRow.state)
                    .where(FollowUpRow.draft_id == draft_id)
                    .order_by(FollowUpRow.id.desc())
                    .limit(1)
                )
                if last != state:
                    session.add(FollowUpRow(draft_id=draft_id, state=state))
                    done.changed += 1
                    logger.info("Now: %s", state)
    return done
