import os
from collections.abc import Iterator

import pytest
from pydantic import SecretStr
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker
from testcontainers.community.postgres import PostgresContainer

from draftline.core.db.connection import connect, migrate, session_factory
from draftline.core.db.tables import UserRow

os.environ.pop("DRAFTLINE_HUBSPOT_TOKEN", None)  # A test must never reach a real CRM.


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    """A real, temporary Postgres. Same image as docker-compose.yml. Needs Docker."""
    with (
        PostgresContainer("postgres:17-alpine", driver="psycopg") as postgres,
        connect(SecretStr(postgres.get_connection_url())) as engine,
    ):
        migrate(engine)
        yield engine


@pytest.fixture
def sessions(engine: Engine) -> Iterator[sessionmaker[Session]]:
    """A clean database with a reviewer and a viewer who cannot sign in."""
    made = session_factory(engine)
    with made.begin() as session:
        session.add(UserRow(username="rita", password_hash="none", role="reviewer"))
        session.add(UserRow(username="vic", password_hash="none", role="viewer"))
    yield made
    with engine.begin() as connection:  # TRUNCATE skips the row triggers that forbid DELETE.
        connection.execute(text("TRUNCATE runs, batches, users CASCADE"))
