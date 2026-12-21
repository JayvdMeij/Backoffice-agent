"""Turn a rejected draft into an eval case, so the same mistake is measured from now on."""

import json
from collections.abc import Mapping
from contextlib import suppress
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Literal
from uuid import UUID

import yaml
from pydantic import JsonValue
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from draftline.core.approval import Actor
from draftline.core.config import Settings
from draftline.core.db.tables import DraftRow, EvalCaseRow, RunRow
from draftline.core.evals.cases import (
    CaseInput,
    CorrectionField,
    EvalCase,
    Expected,
    Split,
    load_cases,
)
from draftline.core.evals.harness import run_eval
from draftline.core.evals.report import EvalMeta
from draftline.core.llm.budget import Budget
from draftline.core.llm.replay import CopyingReplayBackend
from draftline.core.models import StrictModel
from draftline.core.redaction import redact_text
from draftline.core.workflow import AnyWorkflow

Correction = Mapping[str, list[str]]


class FeedbackError(Exception):
    """This draft cannot become an eval case like this."""


class NewCase(StrictModel):
    """What was made, for the person who has to check and commit it."""

    case_id: str
    yaml: str
    split: Split
    files: list[str]
    """Paths in the repository. Empty when nothing could be saved here."""
    outcome: Literal["fails", "passes", "needs_live_run", "not_saved"]
    """What the case does in mock mode right now. Failing is what we want to see."""
    failed_checks: list[str]
    possible_names: list[str]


def make_eval_case(
    draft_id: UUID,
    correction: Correction,
    actor: Actor,
    *,
    workflow: AnyWorkflow,
    sessions: sessionmaker[Session],
    settings: Settings,
    now: datetime,
) -> NewCase:
    """Write a case from a rejected draft. Works once per draft."""
    if actor.role != "reviewer":
        raise FeedbackError("only a reviewer can make an eval case")
    with sessions.begin() as session:
        draft = session.scalar(select(DraftRow).where(DraftRow.id == draft_id).with_for_update())
        if draft is None or draft.status != "rejected" or draft.input is None:
            raise FeedbackError("only a rejected draft with a saved input can become an eval case")
        if session.get(EvalCaseRow, draft_id):
            raise FeedbackError("this draft already became an eval case")
        run = session.get_one(RunRow, draft.run_id)
        item = workflow.case_input(workflow.input_model.model_validate(draft.input))
        try:
            answer = workflow.right_answer(_checked(correction, workflow.correction_fields))
        except ValueError as error:
            raise FeedbackError(str(error)) from error
        case = EvalCase(
            id=f"rejected-{draft_id.hex[:8]}",
            category=answer.category,
            split=_split(settings.evals_dir / workflow.name / "cases", item.group),
            origin=item.origin,
            as_of=run.as_of,
            input=item.input,
            expected=answer.expected,
            why=redact_text(draft.reason or ""),
        )
        made = _save(case, item, workflow, settings, now)
        session.add(
            EvalCaseRow(
                draft_id=draft_id,
                case_id=case.id,
                created_by=actor.user_id,
                result=made.model_dump(mode="json"),
            )
        )
    return made


def _checked(correction: Correction, fields: list[CorrectionField]) -> dict[str, list[str]]:
    """Only accept answers that were on the form."""
    unknown = set(correction) - {field.name for field in fields}
    if unknown:
        raise ValueError(f"unknown field: {', '.join(sorted(unknown))}")
    checked = {}
    for field in fields:
        chosen = [option for option in field.options if option in correction.get(field.name, [])]
        if len(chosen) != len(set(correction.get(field.name, []))):
            raise ValueError(f"{field.label}: choose from {', '.join(field.options)}")
        if not field.multiple and len(chosen) != 1:
            raise ValueError(f"{field.label}: choose one")
        checked[field.name] = chosen
    return checked


def _split(folder: Path, group: str) -> Split:
    """Return dev, because someone has seen this mistake.

    A case about the same input as an existing one joins its split. Otherwise a dev case would
    give away the answer to a holdout case.
    """
    try:
        cases = load_cases(folder)
    except FileNotFoundError:
        return "dev"
    return next((case.split for case in cases if group in json.dumps(case.input)), "dev")


def _save(
    case: EvalCase, item: CaseInput, workflow: AnyWorkflow, settings: Settings, now: datetime
) -> NewCase:
    """Write the files and try the case. Without write access, only return the text."""
    evals = settings.evals_dir / workflow.name
    text = _to_yaml(case)
    files = {f"fixtures/{name}": settings.fixtures_dir / name for name in item.files}
    # A fixture that is already there belongs to other cases, so it is never replaced.
    new = {name: path for name, path in files.items() if not path.exists()}
    case_file = evals / "cases" / f"{case.id}.yaml"
    result = NewCase(
        case_id=case.id,
        yaml=text,
        split=case.split,
        files=[],
        outcome="not_saved",
        failed_checks=[],
        possible_names=item.possible_names,
    )
    try:
        for name, path in new.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(item.files[name.removeprefix("fixtures/")])
        case_file.parent.mkdir(parents=True, exist_ok=True)
        case_file.write_text(text, encoding="utf-8", newline="\n")
        copied, outcome, failed = _try(case, workflow, settings, now)
    except OSError:
        for path in (case_file, *new.values()):
            # Linux says "not a directory" when a folder on the way is a file, Windows "not found".
            with suppress(FileNotFoundError, NotADirectoryError):
                path.unlink()
        return result
    return result.model_copy(
        update={
            "files": [f"evals/{workflow.name}/cases/{case_file.name}", *new, *copied],
            "outcome": outcome,
            "failed_checks": failed,
        }
    )


def _try(
    case: EvalCase, workflow: AnyWorkflow, settings: Settings, now: datetime
) -> tuple[list[str], Literal["fails", "passes", "needs_live_run"], list[str]]:
    """Replay the answer that was rejected. The case should fail, or it guards nothing."""
    backend = CopyingReplayBackend(
        settings.evals_dir / workflow.name / "recordings",
        settings.cache_dir / "recordings" / workflow.name,
    )
    meta = EvalMeta(
        workflow=workflow.name,
        workflow_version=workflow.version,
        mode="mock",
        model=settings.model,
        commit="unknown",
        created_at=now,
    )
    [result] = run_eval(workflow, [case], backend, Budget(Decimal(0)), meta).cases
    copied = [f"evals/{workflow.name}/recordings/{path.name}" for path in backend.copied]
    if result.error:
        return copied, "needs_live_run", [result.error]
    failed = [score.check for score in result.scores if not score.passed]
    return copied, "fails" if failed else "passes", failed


def _to_yaml(case: EvalCase) -> str:
    """Write it like the cases that people wrote."""
    data: dict[str, JsonValue] = case.model_dump(mode="json")
    data["expected"] = {
        name: value
        for name, value in case.expected.model_dump(mode="json").items()
        if name in Expected.model_fields and value
    }
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=100)
