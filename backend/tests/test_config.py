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
