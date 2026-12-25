"""Application settings, read from environment variables."""

import os
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal, Self

from pydantic import Field, SecretStr, field_validator, model_validator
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
    trust_visitor_header: bool = False
    """Count visitors by the address the dashboard passes on. Only safe when nobody but the
    dashboard can reach this API."""
    demo: bool = False
    """The public demo: anyone can look around, and there is no API key."""
    app_database_user: str | None = None
    """The database user for the API. ``draftline migrate`` creates it, as the owner."""
    app_database_password: SecretStr | None = None
    mcp_database_user: str | None = None
    """The database user for the MCP server, which cannot decide. Also made by ``migrate``."""
    mcp_database_password: SecretStr | None = None
    mcp_database_url: SecretStr = SecretStr(
        "postgresql+psycopg://draftline_mcp:draftline-mcp@127.0.0.1:5432/draftline"
    )
    """What the MCP server connects with. It never uses ``database_url``."""
    dashboard_url: str = "http://localhost:3000"
    """Where a person reviews a draft. The MCP server links to it."""
    hubspot_token: SecretStr | None = None
    """Without it, an approved lead becomes a file."""
    run_budget_usd: Annotated[Decimal, Field(gt=0)] = Decimal("0.50")
    daily_budget_usd: Annotated[Decimal, Field(gt=0)] = Decimal("0.50")
    """What all live runs together may cost per day, before the daily job stops."""
    monthly_budget_usd: Annotated[Decimal, Field(gt=0)] = Decimal(2)
    evals_dir: Path = Path("../evals")
    """Relative to the folder the command runs in, normally ``backend/``."""
    outbox_dir: Path = Path("../outbox")
    fixtures_dir: Path = Path("../fixtures")
    cache_dir: Path = Path("../.cache")
    inbox_dir: Path = Path("../inbox")
    """Emails to answer, as .eml files. For the inbound workflow."""

    @field_validator("hubspot_token")
    @classmethod
    def _empty_is_none(cls, token: SecretStr | None) -> SecretStr | None:
        """Docker Compose passes a variable that is not set as an empty text."""
        return token if token and token.get_secret_value().strip() else None

    @model_validator(mode="after")
    def _safe_combination(self) -> Self:
        if self.demo and os.environ.get("ANTHROPIC_API_KEY"):
            raise ValueError("the demo must not have an API key")
        if self.demo and self.hubspot_token:
            raise ValueError("the demo must not be able to reach HubSpot")
        if (self.app_database_user is None) != (self.app_database_password is None):
            raise ValueError("set both the user and the password of the application, or neither")
        if (self.mcp_database_user is None) != (self.mcp_database_password is None):
            raise ValueError("set both the user and the password of the MCP server, or neither")
        return self


@lru_cache
def get_settings() -> Settings:
    """Return the settings, read once per process."""
    return Settings()
