"""Connect to Postgres and bring the tables up to date."""

from collections.abc import Iterator
from contextlib import contextmanager

from alembic import command
from alembic.config import Config
from pydantic import SecretStr
from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker


@contextmanager
def connect(url: SecretStr) -> Iterator[Engine]:
    """Open a pool of connections and close it afterwards.

    The URL holds a password, so it stays out of logs.
    """
    engine = create_engine(
        url.get_secret_value(), pool_pre_ping=True, connect_args={"connect_timeout": 5}
    )
    try:
        yield engine
    finally:
        engine.dispose()


def session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create sessions whose objects stay readable after a commit."""
    return sessionmaker(engine, expire_on_commit=False)


def alembic_config() -> Config:
    """Migrations ship inside the package, so the container can run them too."""
    config = Config()
    config.set_main_option("script_location", "draftline.core.db:migrations")
    return config


def migrate(engine: Engine) -> None:
    """Apply all migrations that have not run yet, in one transaction."""
    config = alembic_config()
    with engine.begin() as connection:
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
