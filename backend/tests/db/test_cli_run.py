from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, sessionmaker
from typer.testing import CliRunner

from draftline.cli import app
from draftline.core.approval import Actor, ApprovalQueue
from draftline.core.config import get_settings
from draftline.core.context import ActionContext
from draftline.core.db.tables import DraftRow, RunRow, StepRow
from draftline.workflows.example import workflow

pytestmark = pytest.mark.db

ROOT = Path(__file__).parents[3]


@pytest.fixture(autouse=True)
def settings(engine: Engine, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    url = engine.url.render_as_string(hide_password=False)
    monkeypatch.setenv("DRAFTLINE_DATABASE_URL", url)
    monkeypatch.setenv("DRAFTLINE_EVALS_DIR", str(ROOT / "evals"))
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_from_note_to_approved_file(sessions: sessionmaker[Session], tmp_path: Path) -> None:
    note = ROOT / "fixtures" / "example_note.yaml"

    result = CliRunner().invoke(
        app, ["run", "example", "--input", str(note), "--as-of", "2026-12-21"]
    )

    assert result.exit_code == 0, result.output
    assert "waiting for approval" in result.output
    with sessions() as session:
        run = session.scalars(select(RunRow)).one()
        step = session.scalars(select(StepRow)).one()
        draft = session.scalars(select(DraftRow)).one()
    assert (run.status, run.mode, run.cost_usd) == ("succeeded", "mock", Decimal(0))
    assert (step.prompt, step.input_refs) == ("triage.v1", ["note-001"])
    assert (draft.status, draft.payload["pump_id"]) == ("pending", "P-204")
    assert draft.input is not None
    assert draft.sources == [{"id": "note-001", "text": draft.input["text"]}]
    assert draft.view is not None
    assert draft.view["title"] == "Work order for pump P-204"

    queue = ApprovalQueue(sessions)
    queue.approve(draft.id, Actor("rita", "reviewer"), workflow)
    queue.execute(draft.id, workflow, ActionContext(as_of=run.as_of, outbox=tmp_path))
    assert [path.name for path in tmp_path.iterdir()] == [f"work-order-{draft.id}.json"]


def test_a_failed_run_leaves_no_draft(sessions: sessionmaker[Session], tmp_path: Path) -> None:
    note = tmp_path / "note.yaml"
    note.write_text("reference: note-x\ntext: never recorded\n", encoding="utf-8")

    result = CliRunner().invoke(app, ["run", "example", "--input", str(note)])

    assert result.exit_code == 2
    assert "RecordingNotFoundError" in result.output
    with sessions() as session:
        run = session.scalars(select(RunRow)).one()
        assert session.scalars(select(DraftRow)).all() == []
    assert run.status == "failed"
