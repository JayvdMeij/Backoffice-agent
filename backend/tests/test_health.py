from importlib.metadata import version

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from draftline.api.app import create_app
from draftline.core.config import Settings


def test_health_reports_ok_with_version_and_environment() -> None:
    response = TestClient(create_app(Settings(environment="ci"))).get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "version": version("draftline"),
        "environment": "ci",
        "demo": False,
    }


def test_ready_says_no_without_details_when_the_database_is_away(
    caplog: pytest.LogCaptureFixture,
) -> None:
    away = SecretStr("postgresql+psycopg://someone:secret@127.0.0.1:1/nothing")
    with TestClient(create_app(Settings(database_url=away))) as client:
        response = client.get("/ready")

        assert client.get("/health").status_code == 200
    assert (response.status_code, response.json()) == (503, {"detail": "not ready"})
    assert "does not answer" in caplog.text
    assert "secret" not in caplog.text
