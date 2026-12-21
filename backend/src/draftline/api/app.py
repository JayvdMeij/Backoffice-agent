"""FastAPI application."""

from importlib.metadata import version
from typing import Annotated, Literal

from fastapi import Depends, FastAPI
from pydantic import BaseModel

from draftline.core.config import Settings, get_settings


class HealthResponse(BaseModel):
    """Answer of the health endpoint."""

    status: Literal["ok"]
    version: str
    environment: str


app = FastAPI(title="Draftline API", version=version("draftline"))


@app.get("/health")
def health(settings: Annotated[Settings, Depends(get_settings)]) -> HealthResponse:
    """Report that the API process is up. It does not check the database yet."""
    return HealthResponse(status="ok", version=app.version, environment=settings.environment)
