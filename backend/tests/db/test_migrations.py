import re
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import CheckConstraint, Engine, text

from draftline.core.db.connection import migrate
from draftline.core.db.tables import Base

pytestmark = pytest.mark.db


def test_migrations_and_models_describe_the_same_tables(engine: Engine) -> None:
    with engine.connect() as connection:
        context = MigrationContext.configure(connection, opts={"compare_server_default": True})
        assert compare_metadata(context, Base.metadata) == []

        # Alembic does not compare CHECK constraints, so compare their names here.
        rows = connection.execute(
            text("SELECT conname FROM pg_constraint WHERE contype = 'c' AND conname LIKE 'ck_%'")
        )
        in_database = {row.conname for row in rows}
    in_models = {
        str(constraint.name)
        for table in Base.metadata.tables.values()
        for constraint in table.constraints
        if isinstance(constraint, CheckConstraint)
    }
    assert in_database == in_models


def test_migrating_twice_changes_nothing(engine: Engine) -> None:
    migrate(engine)


def test_tests_and_compose_use_the_same_postgres() -> None:
    root = Path(__file__).parents[3]
    compose = (root / "docker-compose.yml").read_text(encoding="utf-8")
    conftest = (Path(__file__).parents[1] / "conftest.py").read_text(encoding="utf-8")

    assert re.findall(r"postgres:[\w.-]+", compose) == re.findall(r'"(postgres:[\w.-]+)"', conftest)
