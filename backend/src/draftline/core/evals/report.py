"""The result of an eval run: totals, files and the comparison with a baseline."""

from collections import defaultdict
from collections.abc import Iterable
from datetime import date, datetime
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Literal

from pydantic import JsonValue

from draftline.core.evals.cases import Category, Split
from draftline.core.evals.scoring import Score
from draftline.core.models import StrictModel


class CaseResult(StrictModel):
    """How one case went. A crash has an error and no scores."""

    id: str
    category: Category
    split: Split = "dev"
    as_of: date
    scores: list[Score]
    error: str | None = None

    @property
    def passed(self) -> bool:
        """All checks passed. A crash never passes."""
        return self.error is None and all(score.passed for score in self.scores)


class EvalMeta(StrictModel):
    """What was measured, so a score can be traced back."""

    workflow: str
    workflow_version: str
    mode: Literal["mock", "live"]
    model: str
    commit: str
    created_at: datetime


class EvalReport(StrictModel):
    """A complete eval run."""

    meta: EvalMeta
    prompts: dict[str, str]
    """Prompt name to hash."""
    cost_usd: Decimal
    cases: list[CaseResult]

    @property
    def errors(self) -> list[CaseResult]:
        """Cases that crashed."""
        return [case for case in self.cases if case.error is not None]


def _rates(cases: Iterable[CaseResult]) -> dict[str, Fraction]:
    """Share of passed cases per category and passed checks per kind of check."""
    totals: dict[str, list[bool]] = defaultdict(list)
    for case in cases:
        totals["all cases"].append(case.passed)
        totals[f"category {case.category}"].append(case.passed)
        totals[f"split {case.split}"].append(case.passed)
        for score in case.scores:
            totals[f"check {score.check}"].append(score.passed)
    return {name: Fraction(sum(totals[name]), len(totals[name])) for name in sorted(totals)}


def regressions(baseline: EvalReport, current: EvalReport) -> list[str]:
    """Explain what got worse. Only compares cases that are in the baseline.

    New cases are left out: adding a difficult case is progress, not a regression.
    """
    known = {case.id for case in baseline.cases}
    compared = [case for case in current.cases if case.id in known]
    problems = [
        f"case {case_id} is missing" for case_id in sorted(known - {c.id for c in compared})
    ]
    if baseline.meta.mode == "live":
        # Mock mode cannot tell whether a new prompt is better, so that needs a live run.
        problems += [
            f"prompt {name} changed or was not used; run a live eval and save a new baseline"
            for name, prompt_hash in sorted(baseline.prompts.items())
            if current.prompts.get(name) != prompt_hash
        ]
    now = _rates(compared)
    for name, before in _rates(baseline.cases).items():
        after = now.get(name)
        if after is None:
            problems.append(f"{name} is no longer measured")
        elif after < before:
            problems.append(f"{name} went from {float(before):.0%} to {float(after):.0%}")
    return problems


def to_markdown(report: EvalReport) -> str:
    """Summarise a report for people."""
    meta = report.meta
    passed = sum(case.passed for case in report.cases)
    lines = [
        f"# Eval: {meta.workflow}",
        "",
        f"**{passed} of {len(report.cases)} cases passed.**",
        "",
        f"- Mode: {meta.mode}"
        + (" (replayed answers, no new measurement)" * (meta.mode == "mock")),
        f"- Model: {meta.model}",
        f"- Workflow version: {meta.workflow_version}",
        f"- Prompts: {', '.join(f'{k} ({v})' for k, v in sorted(report.prompts.items())) or '-'}",
        f"- Commit: {meta.commit}",
        f"- Date: {meta.created_at:%Y-%m-%d %H:%M} UTC",
        f"- Cost: ${report.cost_usd:.4f}",
        "",
        "| Score | Passed |",
        "|---|---|",
    ]
    lines += [f"| {name} | {float(rate):.0%} |" for name, rate in _rates(report.cases).items()]
    failed = [case for case in report.cases if not case.passed]
    if failed:
        lines += ["", "## Failed cases", ""]
        for case in failed:
            lines.append(f"- **{case.id}** ({case.category})")
            if case.error:
                lines.append(f"  - crashed: {case.error}")
            lines += [
                f"  - {score.check}: expected {_show(score.expected)}, got {_show(score.actual)}"
                for score in case.scores
                if not score.passed
            ]
    return "\n".join(lines) + "\n"


def _show(value: JsonValue) -> str:
    return f"`{value!r}`"


def save_report(report: EvalReport, folder: Path) -> Path:
    """Write the report as JSON and Markdown, and return the JSON path."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{report.meta.created_at:%Y%m%dT%H%M%S}-{report.meta.mode}.json"
    path.write_text(report.model_dump_json(indent=2) + "\n", encoding="utf-8", newline="\n")
    path.with_suffix(".md").write_text(to_markdown(report), encoding="utf-8", newline="\n")
    return path


def load_report(path: Path) -> EvalReport:
    """Read a report, for example a baseline."""
    return EvalReport.model_validate_json(path.read_text(encoding="utf-8"))
