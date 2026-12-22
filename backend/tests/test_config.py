import pytest
from pydantic import ValidationError

from draftline.core.config import Settings


def test_environment_is_read_from_prefixed_variable(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DRAFTLINE_ENVIRONMENT", "production")

    assert Settings().environment == "production"


def test_unknown_environment_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DRAFTLINE_ENVIRONMENT", "staging")

    with pytest.raises(ValidationError):
        Settings()


def test_the_demo_refuses_to_start_with_an_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert Settings(demo=True).demo

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")

    with pytest.raises(ValidationError, match="must not have an API key"):
        Settings(demo=True)


def test_a_database_user_needs_a_password() -> None:
    with pytest.raises(ValidationError, match="or neither"):
        Settings(app_database_user="someone")
