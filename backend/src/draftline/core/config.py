"""Application settings, read from environment variables."""

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Settings shared by the API and, later, the CLI.

    Every variable has the ``DRAFTLINE_`` prefix, for example ``DRAFTLINE_ENVIRONMENT``.
    """

    model_config = SettingsConfigDict(env_prefix="DRAFTLINE_", extra="ignore")

    environment: Literal["local", "ci", "production"] = "local"


@lru_cache
def get_settings() -> Settings:
    """Return the settings, read once per process."""
    return Settings()
