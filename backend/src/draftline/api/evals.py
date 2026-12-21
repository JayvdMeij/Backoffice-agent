"""Look at saved eval runs."""

import re
from collections.abc import Iterator
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from fastapi import APIRouter, HTTPException

from draftline.api.sessions import AppSettings
from draftline.core.evals.report import CaseResult, EvalReport, load_report
from draftline.core.models import StrictModel

router = APIRouter(prefix="/evals")

_NAME = re.compile(r"[\w-]+")


class Rate(StrictModel):
    """How many cases passed."""

    passed: int
    total: int


class EvalRun(StrictModel):
    """One saved measurement."""

    name: str
    workflow: str
    workflow_version: str
    model: str
    prompts: list[str]
    commit: str
    created_at: datetime
    cost_usd: Decimal
    cases: Rate
    categories: dict[str, Rate]


class EvalDetail(StrictModel):
    """A measurement with the cases that failed."""

    run: EvalRun
    failed: list[CaseResult]


@router.get("")
def list_evals(settings: AppSettings) -> list[EvalRun]:
    """List measurements, newest first. Mock runs replay answers, so they are left out."""
    runs = [_run(path, load_report(path)) for path in _files(settings.evals_dir / "results")]
    return sorted(runs, key=lambda run: run.created_at, reverse=True)


@router.get("/{workflow}/{name}")
def get_eval(workflow: str, name: str, settings: AppSettings) -> EvalDetail:
    """Return one measurement."""
    path = settings.evals_dir / "results" / workflow / f"{name}.json"
    if not (_NAME.fullmatch(workflow) and _NAME.fullmatch(name) and path.is_file()):
        raise HTTPException(404, "there is no such eval run")
    report = load_report(path)
    return EvalDetail(
        run=_run(path, report), failed=[case for case in report.cases if not case.passed]
    )


def _files(folder: Path) -> Iterator[Path]:
    """Saved runs are in a folder per workflow. Other JSON files are next to those folders."""
    return (path for path in folder.glob("*/*.json") if not path.stem.endswith("-mock"))


def _run(path: Path, report: EvalReport) -> EvalRun:
    by_category: dict[str, list[CaseResult]] = {}
    for case in report.cases:
        by_category.setdefault(case.category, []).append(case)
    meta = report.meta
    return EvalRun(
        name=path.stem,
        workflow=meta.workflow,
        workflow_version=meta.workflow_version,
        model=meta.model,
        prompts=sorted(report.prompts),
        commit=meta.commit,
        created_at=meta.created_at,
        cost_usd=report.cost_usd,
        cases=_rate(report.cases),
        categories={name: _rate(cases) for name, cases in sorted(by_category.items())},
    )


def _rate(cases: list[CaseResult]) -> Rate:
    return Rate(passed=sum(case.passed for case in cases), total=len(cases))
