from collections.abc import Callable, Iterator
from datetime import date
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import pytest
import yaml
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine
from sqlalchemy.orm import Session, sessionmaker

from draftline.api.app import create_app
from draftline.core.auth import Accounts
from draftline.core.config import Settings
from draftline.core.llm.budget import Budget
from draftline.core.llm.replay import ReplayBackend
from draftline.core.runner import prepare_draft
from draftline.workflows.example import workflow
from draftline.workflows.example.schemas import MaintenanceNote

ROOT = Path(__file__).parents[3]
PASSWORD = "correct horse battery"
SignIn = Callable[[str], TestClient]
Prepare = Callable[[], UUID]


@pytest.fixture
def settings(engine: Engine, tmp_path: Path) -> Settings:
    return Settings(
        environment="ci",
        database_url=SecretStr(engine.url.render_as_string(hide_password=False)),
        outbox_dir=tmp_path / "outbox",
        evals_dir=tmp_path / "evals",
        cache_dir=tmp_path / "cache",
        fixtures_dir=ROOT / "fixtures",
        rate_limit_per_minute=1000,
        rate_limit_per_user=1000,
    )


@pytest.fixture
def sign_in(settings: Settings, sessions: sessionmaker[Session]) -> Iterator[SignIn]:
    """Return a browser for a role, or for nobody."""
    accounts = Accounts(sessions)
    accounts.set_password("rita", PASSWORD)
    accounts.set_password("vic", PASSWORD)
    app = create_app(settings)
    with TestClient(app):

        def make(username: str) -> TestClient:
            client = TestClient(app)
            if username:
                answer = client.post("/login", json={"username": username, "password": PASSWORD})
                assert answer.status_code == 200, answer.text
            return client

        yield make


@pytest.fixture
def prepare(sessions: sessionmaker[Session]) -> Prepare:
    """Put a draft of the example workflow in the queue."""
    data = yaml.safe_load((ROOT / "fixtures" / "example_note.yaml").read_text(encoding="utf-8"))

    def run() -> UUID:
        return prepare_draft(
            workflow,
            MaintenanceNote.model_validate(data),
            sessions=sessions,
            backend=ReplayBackend(ROOT / "evals" / "example" / "recordings"),
            model="claude-sonnet-5-5",
            budget=Budget(Decimal(1)),
            mode="mock",
            as_of=date(2026, 12, 21),
        )

    return run
