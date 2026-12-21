from pathlib import Path

import pytest
from sqlalchemy import Engine, select, text
from sqlalchemy.orm import Session, sessionmaker
from typer.testing import CliRunner

from draftline.cli import app
from draftline.core.approval import Actor
from draftline.core.auth import Accounts, AuthError
from draftline.core.config import get_settings
from draftline.core.db.tables import SessionRow, UserRow

pytestmark = pytest.mark.db

PASSWORD = "correct horse battery"


@pytest.fixture
def accounts(sessions: sessionmaker[Session]) -> Accounts:
    accounts = Accounts(sessions)
    accounts.add("anna", PASSWORD, "reviewer")
    return accounts


def token(accounts: Accounts) -> str:
    signed_in = accounts.sign_in("anna", PASSWORD)
    assert signed_in
    return signed_in[0]


def test_signing_in_and_out(accounts: Accounts) -> None:
    session = token(accounts)

    assert accounts.who_is(session) == Actor("anna", "reviewer")
    accounts.sign_out(session)
    assert accounts.who_is(session) is None


@pytest.mark.parametrize(
    ("username", "password"), [("anna", "wrong password"), ("nobody", PASSWORD), ("rita", "none")]
)
def test_a_wrong_name_or_password_gives_nothing(
    accounts: Accounts, username: str, password: str
) -> None:
    if username == "rita":
        accounts.set_password("rita", PASSWORD)

    assert accounts.sign_in(username, password) is None


def test_a_session_ends(accounts: Accounts, sessions: sessionmaker[Session]) -> None:
    session = token(accounts)
    with sessions.begin() as database:
        database.execute(text("UPDATE sessions SET expires_at = now()"))

    assert accounts.who_is(session) is None


def test_a_new_password_and_blocking_sign_out_everywhere(accounts: Accounts) -> None:
    first = token(accounts)
    accounts.set_password("anna", "another long password")
    assert accounts.who_is(first) is None
    assert accounts.sign_in("anna", PASSWORD) is None

    accounts.disable("anna")
    assert accounts.sign_in("anna", "another long password") is None


def test_the_database_holds_no_password_or_token(
    accounts: Accounts, sessions: sessionmaker[Session]
) -> None:
    session = token(accounts)

    with sessions() as database:
        user = database.get_one(UserRow, "anna")
        row = database.scalars(select(SessionRow)).one()
    assert user.password_hash.startswith("$argon2id$")
    assert session not in row.token_hash


@pytest.mark.parametrize(
    ("username", "password", "message"),
    [
        ("anna", PASSWORD, "already exists"),
        ("Anna Smith", PASSWORD, "lowercase"),
        ("bert", "too short", "at least 12"),
        ("bert", "x" * 201, "at most 200"),
    ],
)
def test_a_bad_account_is_refused(
    accounts: Accounts, username: str, password: str, message: str
) -> None:
    with pytest.raises(AuthError, match=message):
        accounts.add(username, password, "viewer")


def test_an_unknown_user_cannot_be_changed(accounts: Accounts) -> None:
    with pytest.raises(AuthError, match="no user"):
        accounts.disable("nobody")


def test_managing_users_from_the_command_line(
    engine: Engine, sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    url = engine.url.render_as_string(hide_password=False)
    monkeypatch.setenv("DRAFTLINE_DATABASE_URL", url)
    get_settings.cache_clear()
    typed = f"{PASSWORD}\n{PASSWORD}\n"
    try:
        added = CliRunner().invoke(app, ["user", "add", "bert", "--role", "viewer"], input=typed)
        again = CliRunner().invoke(app, ["user", "add", "bert", "--role", "viewer"], input=typed)
        blocked = CliRunner().invoke(app, ["user", "disable", "bert"])
    finally:
        get_settings.cache_clear()

    assert (added.exit_code, again.exit_code, blocked.exit_code) == (0, 2, 0), added.output
    assert PASSWORD not in added.output
    with sessions() as session:
        user = session.get_one(UserRow, "bert")
    assert (user.role, user.active) == ("viewer", False)
