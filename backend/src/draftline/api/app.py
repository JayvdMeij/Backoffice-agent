"""FastAPI application."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from importlib.metadata import version
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from starlette.requests import HTTPConnection

from draftline.api import drafts, evals, login, runs
from draftline.api.rate_limit import RateLimitMiddleware
from draftline.api.sessions import COOKIE, AppSettings, Database, signed_in
from draftline.core.approval import Actor
from draftline.core.auth import Accounts, token_hash
from draftline.core.config import Settings, get_settings
from draftline.core.db.connection import connect, session_factory
from draftline.core.demo import DEMO_USER
from draftline.core.logs import set_up_logs

logger = logging.getLogger(__name__)


class HealthResponse(BaseModel):
    """Answer of the health endpoint."""

    status: Literal["ok"]
    version: str
    environment: str
    demo: bool


class ReadyResponse(BaseModel):
    """Answer of the ready endpoint."""

    status: Literal["ready"]


def health(settings: AppSettings) -> HealthResponse:
    """Report that the API process is up. ``/ready`` checks the database too."""
    return HealthResponse(
        status="ok",
        version=version("draftline"),
        environment=settings.environment,
        demo=settings.demo,
    )


def ready(sessions: Database) -> ReadyResponse:
    """Report whether the API can do its work. It never says what is wrong; the logs do."""
    try:
        with sessions() as session:
            session.execute(text("SELECT 1"))
    except SQLAlchemyError as error:
        logger.error("The database does not answer: %s", type(error).__name__)
        raise HTTPException(503, "not ready") from error
    return ReadyResponse(status="ready")


def _who(connection: HTTPConnection) -> tuple[Actor, str] | None:
    """Look up the user of a session cookie, and how to count their requests."""
    token = connection.cookies.get(COOKIE)
    actor = Accounts(connection.app.state.sessions).who_is(token) if token else None
    if token is None or actor is None:
        return None
    # All visitors of the demo share one account, so there every session counts separately.
    demo = connection.app.state.settings.demo and actor.user_id == DEMO_USER
    return actor, token_hash(token) if demo else actor.user_id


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
        trust_visitor_header=settings.trust_visitor_header,
    )
    app.add_api_route("/health", health)
    app.add_api_route("/ready", ready)
    app.include_router(login.router)
    if settings.demo:
        app.add_api_route("/demo-login", login.demo_login, methods=["POST"])
    for router in (drafts.router, runs.router, evals.router):
        app.include_router(router, dependencies=[Depends(signed_in)])
    return app


# Uvicorn sets up its own loggers before it loads this module.
set_up_logs("uvicorn", "uvicorn.access", as_json=get_settings().environment != "local")
app = create_app(get_settings())
