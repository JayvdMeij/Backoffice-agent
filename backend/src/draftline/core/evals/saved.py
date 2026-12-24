"""Read saved eval runs. The API and the MCP server both show these."""

from collections.abc import Iterator
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from draftline.core.evals.report import CaseResult, EvalReport, load_report
from draftline.core.models import StrictModel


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


def saved_runs(evals_dir: Path) -> list[EvalRun]:
    """List measurements, newest first. Mock runs replay answers, so they are left out."""
    runs = [summarise(path, load_report(path)) for path in _files(evals_dir / "results")]
    return sorted(runs, key=lambda run: run.created_at, reverse=True)


def _files(folder: Path) -> Iterator[Path]:
    """Saved runs are in a folder per workflow. Other JSON files are next to those folders."""
    return (path for path in folder.glob("*/*.json") if not path.stem.endswith("-mock"))


def summarise(path: Path, report: EvalReport) -> EvalRun:
    """Count what passed in one measurement."""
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
