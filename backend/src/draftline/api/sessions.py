"""Who sends this request? Used by every endpoint except health and sign-in."""

from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session, sessionmaker

from draftline.core.approval import Actor
from draftline.core.auth import Accounts
from draftline.core.config import Settings

COOKIE = "draftline_session"


def database(request: Request) -> sessionmaker[Session]:
    """Return the connection to the database that was made at the start."""
    sessions: sessionmaker[Session] = request.app.state.sessions
    return sessions


def app_settings(request: Request) -> Settings:
    """Return the settings the app was made with."""
    settings: Settings = request.app.state.settings
    return settings


Database = Annotated[sessionmaker[Session], Depends(database)]
AppSettings = Annotated[Settings, Depends(app_settings)]


def signed_in(request: Request) -> Actor:
    """Return the user. The rate limiter already looked them up."""
    actor: Actor | None = getattr(request.state, "actor", None)
    if actor is None:
        raise HTTPException(401, "sign in first")
    return actor


SignedIn = Annotated[Actor, Depends(signed_in)]


def reviewer(actor: SignedIn) -> Actor:
    """Only let a reviewer through."""
    if actor.role != "reviewer":
        raise HTTPException(403, "only a reviewer can do this")
    return actor


Reviewer = Annotated[Actor, Depends(reviewer)]


def accounts(sessions: Database) -> Accounts:
    """Return the users and their sessions."""
    return Accounts(sessions)


AccountsDep = Annotated[Accounts, Depends(accounts)]
