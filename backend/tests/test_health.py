from importlib.metadata import version

from fastapi.testclient import TestClient

from draftline.api.app import app
from draftline.core.config import Settings, get_settings


def test_health_reports_ok_with_version_and_environment() -> None:
    app.dependency_overrides[get_settings] = lambda: Settings(environment="ci")
    try:
        response = TestClient(app).get("/health")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "version": version("draftline"),
        "environment": "ci",
    }
