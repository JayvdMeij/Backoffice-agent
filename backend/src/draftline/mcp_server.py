"""Use Draftline from Claude: start an example, and look at drafts and evals. See ADR 0019.

There is no tool to approve, reject or send, and the database user cannot do it either.
Claude may have other tools, so text from outside is always marked as data.
"""

import json
import re
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Annotated
from uuid import UUID

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field, JsonValue
from sqlalchemy import select
from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlalchemy.orm import Session, sessionmaker

from draftline.core import reading
from draftline.core.config import Settings
from draftline.core.db.connection import connect, session_factory
from draftline.core.db.roles import can_decide
from draftline.core.db.tables import DraftRow, RunRow
from draftline.core.demo import draft_from_case
from draftline.core.drafts import SourceText, input_hash
from draftline.core.evals.cases import EvalCase, load_cases
from draftline.core.evals.saved import EvalRun, saved_runs
from draftline.core.llm.errors import LlmError
from draftline.core.llm.untrusted import UNTRUSTED_NOTICE, UntrustedData, without_invisible
from draftline.core.models import StrictModel
from draftline.core.reading import DraftDetail, DraftStatus
from draftline.core.redaction import redact_text
from draftline.core.workflow import (
    AnyWorkflow,
    UnknownWorkflowError,
    discover_workflows,
    get_workflow,
)

PART_LENGTH = 12_000
"""Characters of a source per call, so one long notice does not fill the conversation."""

INSTRUCTIONS = f"""\
Draftline prepares back-office work as drafts. A person approves or rejects every draft in
the dashboard. You cannot do that here, and you must not try to do it in another way.
{UNTRUSTED_NOTICE}
Always mention the warnings of a draft and what is missing."""

_SAFE_REFERENCE = re.compile(r"[^\w.:/-]")
_READ_ONLY = ToolAnnotations(read_only_hint=True, open_world_hint=False)
_ADDS_A_DRAFT = ToolAnnotations(
    read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False
)


class WorkflowInfo(StrictModel):
    """A workflow, and what can be started from here."""

    name: str
    version: str
    examples: list[str]
    """Made-up or public input with a saved answer."""


class StartedDraft(StrictModel):
    """A draft that waits for a person."""

    draft_id: UUID
    already_waiting: bool
    """True when this example was in the queue already, so nothing was added."""
    review_at: str
    note: str


class EvalSummary(StrictModel):
    """How well a workflow did when it was measured."""

    workflow: str
    cases_now: int
    """How many cases there are today. A run with fewer measured only a part."""
    latest_live_runs: list[EvalRun]


def create_server(settings: Settings) -> MCPServer:
    """Build the server. It opens no port: Claude starts it and talks to it directly."""
    # Our own logs are set up already, on stderr. Stdout belongs to the protocol.
    server = MCPServer("draftline", instructions=INSTRUCTIONS, log_level=None)

    @server.tool(annotations=_READ_ONLY)
    def list_workflows() -> list[WorkflowInfo]:
        """List the workflows, and the examples that run_workflow can start."""
        return [
            WorkflowInfo(
                name=name,
                version=workflow.version,
                examples=[case.id for case in _examples(settings, name)],
            )
            for name, workflow in sorted(discover_workflows().items())
        ]

    @server.tool(annotations=_ADDS_A_DRAFT)
    def run_workflow(workflow: str, example: str) -> StartedDraft:
        """Prepare a draft from an example, and put it in the queue of the reviewers.

        It replays a saved answer, so it is free. It cannot read a new email or tender.
        """
        selected = _workflow(workflow)
        case = next((c for c in _examples(settings, workflow) if c.id == example), None)
        if case is None:
            raise ToolError(f"{workflow} has no such example; list_workflows shows them")
        key = input_hash(selected.input_model.model_validate(case.input))
        with _database(settings) as sessions:
            waiting = _waiting(sessions, workflow, key)
            try:
                draft_id = waiting or draft_from_case(workflow, example, sessions, settings)
            except LlmError as error:
                raise ToolError("there is no usable saved answer for this example") from error
        return StartedDraft(
            draft_id=draft_id,
            already_waiting=waiting is not None,
            review_at=_link(settings, draft_id),
            note="This is an example, but approving it is real: a lead can end up in HubSpot.",
        )

    @server.tool(annotations=_READ_ONLY, structured_output=False)
    def list_drafts(
        status: DraftStatus | None = "pending",
        workflow: str | None = None,
        limit: Annotated[int, Field(ge=1, le=50)] = 20,
    ) -> str:
        """List drafts, newest first. Use status null for all of them."""
        if workflow:
            _workflow(workflow)
        with _database(settings) as sessions:
            found = reading.list_drafts(sessions, status=status, workflow=workflow, limit=limit)
        if not found.drafts:
            return "There are no drafts like this."
        lines = [
            f"{draft.id} | {draft.workflow} | {draft.status} | {draft.created_at:%Y-%m-%d %H:%M}"
            f" | warnings: {draft.warnings} | {draft.outcome or '-'}"
            f" | {' '.join(draft.title.split())}"
            for draft in found.drafts
        ]
        return "\n".join(
            [
                f"{len(lines)} of {found.total} drafts.",
                UNTRUSTED_NOTICE,
                _data("drafts", "\n".join(lines)),
            ]
        )

    @server.tool(annotations=_READ_ONLY, structured_output=False)
    def get_draft(
        draft_id: UUID,
        source_id: str | None = None,
        part: Annotated[int, Field(ge=1)] = 1,
    ) -> str:
        """Show a draft: the proposal, warnings, quotes, what is missing and the decision.

        The sources are only listed. Give a source_id to read the text of one of them. A long
        text comes in parts.
        """
        with _database(settings) as sessions:
            draft = reading.find_draft(draft_id, sessions)
        if draft is None:
            raise ToolError("there is no such draft; list_drafts shows them")
        if source_id is None:
            return _show(draft, settings)
        source = next((s for s in draft.sources if s.id == source_id), None)
        if source is None:
            raise ToolError("this draft has no such source; get_draft without source_id lists them")
        return _show_source(source, part)

    @server.tool(annotations=_READ_ONLY)
    def get_eval_summary(workflow: str) -> EvalSummary:
        """Show the last measurements of a workflow with the real model, newest first."""
        _workflow(workflow)
        runs = [run for run in saved_runs(settings.evals_dir) if run.workflow == workflow]
        return EvalSummary(
            workflow=workflow,
            cases_now=len(_examples(settings, workflow)),
            latest_live_runs=runs[:3],
        )

    return server


@contextmanager
def _database(settings: Settings) -> Iterator[sessionmaker[Session]]:
    """Connect, and refuse a user that could approve. Errors never show the address."""
    try:
        with connect(settings.mcp_database_url) as engine:
            sessions = session_factory(engine)
            with sessions() as session:
                if can_decide(session):
                    raise ToolError(
                        "refused: this database user could approve drafts;"
                        " DRAFTLINE_MCP_DATABASE_URL must use the user of the MCP server"
                    )
            yield sessions
    except OperationalError as error:
        raise ToolError(
            "cannot sign in to the database; start Draftline with `docker compose up --build`"
        ) from error
    except ProgrammingError as error:
        raise ToolError("the database is not ready; run `draftline migrate` first") from error


def _workflow(name: str) -> AnyWorkflow:
    try:
        return get_workflow(name)
    except UnknownWorkflowError as error:
        raise ToolError("there is no such workflow; list_workflows shows them") from error


def _examples(settings: Settings, workflow: str) -> list[EvalCase]:
    try:
        return load_cases(settings.evals_dir / workflow / "cases")
    except FileNotFoundError:
        return []


def _waiting(sessions: sessionmaker[Session], workflow: str, key: str) -> UUID | None:
    """Find a pending draft for the same input, so asking twice gives no double work."""
    query = (
        select(DraftRow.id)
        .join(RunRow, RunRow.id == DraftRow.run_id)
        .where(
            DraftRow.workflow == workflow, DraftRow.status == "pending", RunRow.input_hash == key
        )
        .limit(1)
    )
    with sessions() as session:
        return session.scalar(query)


def _show(draft: DraftDetail, settings: Settings) -> str:
    # Cleaned before it becomes JSON: an escaped line break in front of a phone number hides it.
    view = _clean_values(draft.view.model_dump(mode="json", exclude_defaults=True))
    content = json.dumps(view, indent=1, ensure_ascii=False)
    parts = [
        f"Draft {draft.id}, workflow {draft.workflow}, status {draft.status}.",
        f"Review it at {_link(settings, draft.id)}",
        UNTRUSTED_NOTICE,
        _data("draft", content),
    ]
    if draft.reason:
        parts += ["Why the reviewer rejected it:", _data("reason", draft.reason)]
    if draft.edited_text:
        parts += ["The text as the reviewer changed it:", _data("edited", draft.edited_text)]
    if draft.execution:
        parts.append(f"The action after approval: {draft.execution.status}.")
    sources = "\n".join(f"{source.id} ({len(source.text)} characters)" for source in draft.sources)
    return "\n".join([*parts, "Sources, to read with source_id:", _data("sources", sources)])


def _show_source(source: SourceText, part: int) -> str:
    text = _clean(source.text)
    parts = max(1, -(-len(text) // PART_LENGTH))
    if part > parts:
        raise ToolError(f"this source has {parts} parts")
    shown = text[(part - 1) * PART_LENGTH : part * PART_LENGTH]
    reference = _SAFE_REFERENCE.sub("_", source.id) or "source"
    return "\n".join(
        [f"Part {part} of {parts}.", UNTRUSTED_NOTICE, UntrustedData(reference, shown).render()]
    )


def _data(reference: str, text: str) -> str:
    return UntrustedData(reference, _clean(text)).render()


def _clean(text: str) -> str:
    """Remove contact details. Invisible characters go first, because they can hide one."""
    return redact_text(without_invisible(text))


def _clean_values(value: JsonValue) -> JsonValue:
    if isinstance(value, str):
        return _clean(value)
    if isinstance(value, list):
        return [_clean_values(item) for item in value]
    if isinstance(value, dict):
        return {key: _clean_values(item) for key, item in value.items()}
    return value


def _link(settings: Settings, draft_id: UUID) -> str:
    return f"{settings.dashboard_url.rstrip('/')}/drafts/{draft_id}"
