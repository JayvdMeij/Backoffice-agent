"""Look at saved eval runs."""

import re

from fastapi import APIRouter, HTTPException

from draftline.api.sessions import AppSettings
from draftline.core.evals.report import CaseResult, load_report
from draftline.core.evals.saved import EvalRun, saved_runs, summarise
from draftline.core.models import StrictModel

router = APIRouter(prefix="/evals")

_NAME = re.compile(r"[\w-]+")


class EvalDetail(StrictModel):
    """A measurement with the cases that failed."""

    run: EvalRun
    failed: list[CaseResult]


@router.get("")
def list_evals(settings: AppSettings) -> list[EvalRun]:
    """List measurements, newest first. Mock runs replay answers, so they are left out."""
    return saved_runs(settings.evals_dir)


@router.get("/{workflow}/{name}")
def get_eval(workflow: str, name: str, settings: AppSettings) -> EvalDetail:
    """Return one measurement."""
    path = settings.evals_dir / "results" / workflow / f"{name}.json"
    if not (_NAME.fullmatch(workflow) and _NAME.fullmatch(name) and path.is_file()):
        raise HTTPException(404, "there is no such eval run")
    report = load_report(path)
    return EvalDetail(
        run=summarise(path, report), failed=[case for case in report.cases if not case.passed]
    )
