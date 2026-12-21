from importlib.metadata import version

from fastapi.testclient import TestClient

from draftline.api.app import create_app
from draftline.core.config import Settings


def test_health_reports_ok_with_version_and_environment() -> None:
    response = TestClient(create_app(Settings(environment="ci"))).get("/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "version": version("draftline"),
        "environment": "ci",
    }
