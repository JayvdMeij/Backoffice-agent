"""Application settings, read from environment variables."""

from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Settings shared by the API and the CLI.

    Every variable has the ``DRAFTLINE_`` prefix, for example ``DRAFTLINE_ENVIRONMENT``.
    The API key is not here: the Anthropic SDK reads ``ANTHROPIC_API_KEY`` itself.
    """

    model_config = SettingsConfigDict(env_prefix="DRAFTLINE_", extra="ignore")

    environment: Literal["local", "ci", "production"] = "local"
    database_url: SecretStr = SecretStr(
        "postgresql+psycopg://draftline:draftline@127.0.0.1:5432/draftline"
    )
    model: str = "claude-sonnet-5-5"
    rate_limit_per_minute: Annotated[int, Field(gt=0)] = 60
    """Requests to the API per address, for everyone who is not signed in."""
    rate_limit_per_user: Annotated[int, Field(gt=0)] = 120
    run_budget_usd: Annotated[Decimal, Field(gt=0)] = Decimal("0.50")
    daily_budget_usd: Annotated[Decimal, Field(gt=0)] = Decimal("0.50")
    """What all live runs together may cost per day, before the daily job stops."""
    monthly_budget_usd: Annotated[Decimal, Field(gt=0)] = Decimal(2)
    evals_dir: Path = Path("../evals")
    """Relative to the folder the command runs in, normally ``backend/``."""
    outbox_dir: Path = Path("../outbox")
    fixtures_dir: Path = Path("../fixtures")
    cache_dir: Path = Path("../.cache")


@lru_cache
def get_settings() -> Settings:
    """Return the settings, read once per process."""
    return Settings()
