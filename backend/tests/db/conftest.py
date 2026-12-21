from collections.abc import Iterator

import pytest
from pydantic import SecretStr
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker
from testcontainers.community.postgres import PostgresContainer

from draftline.core.db.connection import connect, migrate, session_factory


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    """A real, temporary Postgres. Same image as docker-compose.yml. Needs Docker."""
    with PostgresContainer("postgres:17-alpine", driver="psycopg") as postgres:
        engine = connect(SecretStr(postgres.get_connection_url()))
        migrate(engine)
        yield engine
        engine.dispose()


@pytest.fixture
def sessions(engine: Engine) -> Iterator[sessionmaker[Session]]:
    yield session_factory(engine)
    with engine.begin() as connection:  # TRUNCATE skips the row triggers that forbid DELETE.
        connection.execute(text("TRUNCATE runs, steps, drafts, executions CASCADE"))
