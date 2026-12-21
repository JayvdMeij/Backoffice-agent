"""FastAPI application."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from importlib.metadata import version
from typing import Literal

from fastapi import Depends, FastAPI
from pydantic import BaseModel
from starlette.requests import HTTPConnection

from draftline.api import drafts, evals, login, runs
from draftline.api.rate_limit import RateLimitMiddleware
from draftline.api.sessions import COOKIE, AppSettings, signed_in
from draftline.core.approval import Actor
from draftline.core.auth import Accounts
from draftline.core.config import Settings, get_settings
from draftline.core.db.connection import connect, session_factory
from draftline.core.logs import redact_logs


class HealthResponse(BaseModel):
    """Answer of the health endpoint."""

    status: Literal["ok"]
    version: str
    environment: str


def health(settings: AppSettings) -> HealthResponse:
    """Report that the API process is up. It does not check the database yet."""
    return HealthResponse(
        status="ok", version=version("draftline"), environment=settings.environment
    )


def _who(connection: HTTPConnection) -> Actor | None:
    """Look up the user of a session cookie."""
    token = connection.cookies.get(COOKIE)
    return Accounts(connection.app.state.sessions).who_is(token) if token else None


def create_app(settings: Settings) -> FastAPI:
    """Build the API. Everything needs a sign-in, except health and login."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        with connect(settings.database_url) as engine:
            app.state.sessions = session_factory(engine)
            yield

    # No public description of the API: only the dashboard uses it.
    app = FastAPI(
        title="Draftline API", version=version("draftline"), lifespan=lifespan, openapi_url=None
    )
    app.state.settings = settings
    app.state.login_throttle = login.LoginThrottle()
    app.add_middleware(
        RateLimitMiddleware,
        per_minute=settings.rate_limit_per_minute,
        per_user=settings.rate_limit_per_user,
        identify=_who,
    )
    app.add_api_route("/health", health)
    app.include_router(login.router)
    for router in (drafts.router, runs.router, evals.router):
        app.include_router(router, dependencies=[Depends(signed_in)])
    return app


# Uvicorn sets up its own loggers before it loads this module.
redact_logs(None, "uvicorn", "uvicorn.access")
app = create_app(get_settings())
