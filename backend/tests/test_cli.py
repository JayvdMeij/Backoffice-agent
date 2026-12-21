"""The commands, without a database. See tests/db/test_cli_run.py for `run`."""

import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest
from typer.testing import CliRunner, Result

from draftline.cli import app
from draftline.core.config import get_settings
from draftline.core.evals.report import load_report

EVALS = Path(__file__).parents[2] / "evals"


@pytest.fixture
def evals(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """A copy of the example evals, so tests can change them."""
    folder = tmp_path / "evals"
    shutil.copytree(EVALS / "example", folder / "example")
    monkeypatch.setenv("DRAFTLINE_EVALS_DIR", str(folder))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    get_settings.cache_clear()
    yield folder
    get_settings.cache_clear()


def call(*args: str) -> Result:
    return CliRunner().invoke(app, args)


def test_a_mock_eval_is_free_and_repeatable(evals: Path) -> None:
    first, second = call("eval", "example"), call("eval", "example")

    assert first.exit_code == second.exit_code == 0, first.output
    baseline = load_report(evals / "example" / "baseline.json")
    passed = sum(case.passed for case in baseline.cases)
    assert f"{passed} of 5 cases passed" in first.output
    assert f"{passed} of 5 cases passed" in second.output
    assert "Cost: $0.0000" in first.output


def test_one_case_can_run_alone(evals: Path) -> None:
    result = call("eval", "example", "--case", "borderline-noise")

    assert "1 of 1 cases passed" in result.output


def test_the_committed_baseline_is_met(evals: Path) -> None:
    result = call("eval", "example", "--baseline", str(evals / "example" / "baseline.json"))

    assert result.exit_code == 0, result.output


def test_a_worse_answer_fails_the_baseline(evals: Path) -> None:
    for path in (evals / "example" / "recordings").glob("*.json"):
        text = path.read_text(encoding="utf-8")
        path.write_text(text.replace("high", "normal"), encoding="utf-8")

    result = call("eval", "example", "--baseline", str(evals / "example" / "baseline.json"))

    assert result.exit_code == 1
    assert "Worse than the baseline: all cases went from" in result.output


def test_a_missing_recording_fails_the_eval_with_an_explanation(evals: Path) -> None:
    shutil.rmtree(evals / "example" / "recordings")

    result = call("eval", "example")

    assert result.exit_code == 1
    assert "0 of 5 cases passed" in result.output
    assert "--mode live --record" in result.output


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["eval", "example", "--mode", "live"], "needs --budget-usd"),
        (["eval", "example", "--record"], "only works with --mode live"),
        (["eval", "nope"], "unknown workflow"),
        (["eval", "example", "--case", "nope"], "unknown case: nope"),
        (["eval", "example", "--split", "holdout"], "no case is left"),
        (["run", "example", "--limit", "0"], "greater than or equal to 1"),
        (["eval", "example", "--budget-usd", "0"], "more than 0"),
        (["eval", "example", "--budget-usd", "NaN"], "more than 0"),
        (["run", "example", "--as-of", "21-12-2026"], "2026-12-21"),
    ],
)
def test_wrong_use_is_explained(evals: Path, args: list[str], message: str) -> None:
    result = call(*args)

    assert result.exit_code == 2
    assert message in result.output
