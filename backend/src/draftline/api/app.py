"""FastAPI application."""

from importlib.metadata import version
from typing import Annotated, Literal

from fastapi import Depends, FastAPI
from pydantic import BaseModel

from draftline.api.rate_limit import RateLimitMiddleware
from draftline.core.config import Settings, get_settings
from draftline.core.logs import redact_logs


class HealthResponse(BaseModel):
    """Answer of the health endpoint."""

    status: Literal["ok"]
    version: str
    environment: str


# Uvicorn sets up its own loggers before it loads this module.
redact_logs(None, "uvicorn", "uvicorn.access")

app = FastAPI(title="Draftline API", version=version("draftline"))
app.add_middleware(RateLimitMiddleware, per_minute=get_settings().rate_limit_per_minute)


@app.get("/health")
def health(settings: Annotated[Settings, Depends(get_settings)]) -> HealthResponse:
    """Report that the API process is up. It does not check the database yet."""
    return HealthResponse(status="ok", version=app.version, environment=settings.environment)
