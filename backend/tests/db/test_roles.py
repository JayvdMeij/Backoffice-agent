"""The user of the application can do its work, and cannot get around the approval rules."""

from collections.abc import Iterator
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import URL, Engine, text
from sqlalchemy.exc import OperationalError, ProgrammingError
from sqlalchemy.orm import Session, sessionmaker

from draftline.api.app import create_app
from draftline.core.auth import Accounts
from draftline.core.config import Settings
from draftline.core.daily import Limits, run_batch
from draftline.core.db.connection import connect, migrate, session_factory
from draftline.core.db.roles import RIGHTS, set_up_app_role
from draftline.core.db.tables import Base
from draftline.core.demo import draft_from_case
from draftline.core.llm.replay import ReplayBackend
from draftline.workflows.example import workflow

pytestmark = pytest.mark.db

ROOT = Path(__file__).parents[3]
PASSWORD = 'it\'s a "long" password'


@pytest.fixture
def settings(engine: Engine, sessions: sessionmaker[Session], tmp_path: Path) -> Settings:
    set_up_app_role(engine, "app_user", SecretStr("an older password"))
    set_up_app_role(engine, "app_user", SecretStr(PASSWORD))  # Repeating brings it up to date.
    url = engine.url.set(username="app_user", password=PASSWORD)
    return Settings(
        database_url=SecretStr(url.render_as_string(hide_password=False)),
        evals_dir=ROOT / "evals",
        fixtures_dir=ROOT / "fixtures",
        outbox_dir=tmp_path,
    )


@pytest.fixture
def app_engine(settings: Settings) -> Iterator[Engine]:
    with connect(settings.database_url) as made:
        yield made


def test_every_table_has_rights_on_purpose() -> None:
    assert set(RIGHTS) == set(Base.metadata.tables)


def test_the_whole_review_works_as_this_user(
    settings: Settings, sessions: sessionmaker[Session], app_engine: Engine
) -> None:
    Accounts(sessions).set_password("rita", PASSWORD)
    limited = session_factory(app_engine)
    drafts = [
        draft_from_case("example", case, limited, settings)
        for case in ("borderline-noise", "missing-info-no-pump")
    ]

    with TestClient(create_app(settings)) as client:
        signed_in = client.post("/login", json={"username": "rita", "password": PASSWORD})
        approved = client.post(f"/drafts/{drafts[0]}/approve").json()
        rejected = client.post(f"/drafts/{drafts[1]}/reject", json={"reason": "no"}).json()
        assert client.post("/logout").status_code == 204

    assert signed_in.status_code == 200
    assert approved["execution"]["status"] == "succeeded"
    assert rejected["status"] == "rejected"


def test_a_reply_can_be_changed_as_this_user(
    settings: Settings, sessions: sessionmaker[Session], app_engine: Engine, tmp_path: Path
) -> None:
    Accounts(sessions).set_password("rita", PASSWORD)
    limited = session_factory(app_engine)
    drafts = [
        f"/drafts/{draft_from_case('inbound', case, limited, settings)}"
        for case in ("warranty-period", "spam-seo")
    ]

    with TestClient(create_app(settings)) as client:
        client.post("/login", json={"username": "rita", "password": PASSWORD})
        proposed = client.get(drafts[0]).json()["view"]["editable"]["text"]
        too_long = client.post(f"{drafts[0]}/approve", json={"edited_text": "x" * 20_001})
        changed = client.post(f"{drafts[0]}/approve", json={"edited_text": "Mijn eigen tekst"})
        no_reply = client.post(f"{drafts[1]}/approve", json={"edited_text": "Hallo"})

    assert (too_long.status_code, no_reply.status_code) == (422, 409)
    assert changed.json()["edited_text"] == "Mijn eigen tekst"
    assert changed.json()["view"]["editable"]["text"] == proposed
    [saved] = tmp_path.glob("reply-*.eml")
    assert b"Mijn eigen tekst" in saved.read_bytes()
    assert b"garantie" not in saved.read_bytes()


def test_the_daily_job_works_as_this_user(settings: Settings, app_engine: Engine) -> None:
    result = run_batch(
        workflow,
        engine=app_engine,
        backend=ReplayBackend(settings.evals_dir),
        model="m",
        mode="live",
        limits=Limits(Decimal(1), Decimal(1), 5),
        now=datetime.now(UTC),
    )

    assert result.status == "succeeded"


@pytest.mark.parametrize(
    "statement",
    [
        "ALTER TABLE drafts DISABLE TRIGGER ALL",
        "SET session_replication_role = replica",
        "DROP TRIGGER guard_draft ON drafts",
        "CREATE OR REPLACE FUNCTION guard_draft() RETURNS trigger LANGUAGE sql AS 'SELECT 1'",
        "UPDATE users SET role = 'reviewer' WHERE username = 'vic'",
        "UPDATE users SET password_hash = 'x'",
        "INSERT INTO users (username, password_hash, role) VALUES ('eve', 'x', 'reviewer')",
        "DELETE FROM executions",
        "DELETE FROM drafts",
        "TRUNCATE drafts CASCADE",
        "UPDATE steps SET cost_usd = 0",
        "CREATE TABLE mine (id int)",
    ],
)
def test_it_cannot_get_around_the_rules(app_engine: Engine, statement: str) -> None:
    with (
        app_engine.connect() as connection,
        pytest.raises(ProgrammingError, match=r"permission denied|must be owner"),
    ):
        connection.execute(text(statement))


def test_an_owner_without_superuser_rights_can_set_it_up(engine: Engine) -> None:
    """A database in the cloud never gives us a superuser."""
    with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as connection:
        connection.execute(text("CREATE ROLE cloud_admin LOGIN CREATEROLE PASSWORD 'x'"))
        connection.execute(text("CREATE DATABASE private OWNER cloud_admin"))
    own = engine.url.set(username="cloud_admin", password="x", database="private")
    app = own.set(username="private_app", password=PASSWORD)

    def secret(url: URL) -> SecretStr:
        return SecretStr(url.render_as_string(hide_password=False))

    with connect(secret(own)) as owner:
        for _ in range(2):
            migrate(owner)
            set_up_app_role(owner, "private_app", SecretStr(PASSWORD))
        set_up_app_role(engine, "app_user", SecretStr(PASSWORD))
    with connect(secret(app)) as limited, limited.connect() as connection:
        assert connection.scalar(text("SELECT count(*) FROM drafts")) == 0
    # The application of the other environment cannot connect to this database.
    other = app.set(username="app_user")
    with connect(secret(other)) as limited, pytest.raises(OperationalError, match="permission"):
        limited.connect()
