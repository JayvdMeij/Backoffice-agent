"""Users, passwords and sessions. See ADR 0012."""

import hashlib
import re
import secrets
from datetime import timedelta
from typing import Literal

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from sqlalchemy import delete, func, select, update
from sqlalchemy.orm import Session, sessionmaker

from draftline.core.approval import Actor
from draftline.core.db.tables import SessionRow, UserRow

Role = Literal["reviewer", "viewer"]
SESSION_LENGTH = timedelta(hours=12)
MIN_PASSWORD_LENGTH = 12
_MAX_PASSWORD_LENGTH = 200
_USERNAME = re.compile(r"[a-z0-9][a-z0-9._-]{1,31}")

_hasher = PasswordHasher()
# Checked when a user does not exist, so that takes as long as a wrong password.
_NOBODY = _hasher.hash(secrets.token_urlsafe(16))


class AuthError(Exception):
    """An account cannot be made or changed like this."""


class Accounts:
    """Manages users and their sessions."""

    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def add(self, username: str, password: str, role: Role) -> None:
        """Create a user."""
        if not _USERNAME.fullmatch(username):
            raise AuthError(
                "a username has 2 to 32 lowercase letters, digits, dots, dashes or underscores"
            )
        password_hash = _hash(password)
        with self._sessions.begin() as session:
            if session.get(UserRow, username):
                raise AuthError(f"user {username!r} already exists")
            session.add(UserRow(username=username, password_hash=password_hash, role=role))

    def set_password(self, username: str, password: str) -> None:
        """Change a password and sign the user out everywhere."""
        self._change(username, password_hash=_hash(password))

    def disable(self, username: str) -> None:
        """Block a user and sign them out. The name stays, because decisions refer to it."""
        self._change(username, active=False)

    def enable(self, username: str) -> None:
        """Let a blocked user in again."""
        self._change(username, active=True)

    def _change(self, username: str, **values: object) -> None:
        with self._sessions.begin() as session:
            found = session.scalar(
                update(UserRow)
                .where(UserRow.username == username)
                .values(**values)
                .returning(UserRow.username)
            )
            if found is None:
                raise AuthError(f"there is no user {username!r}")
            session.execute(delete(SessionRow).where(SessionRow.username == username))

    def sign_in(self, username: str, password: str) -> tuple[str, Actor] | None:
        """Return a new session token, or None. It never says what was wrong."""
        with self._sessions() as session:
            user = session.get(UserRow, username)
        try:
            _hasher.verify(user.password_hash if user else _NOBODY, password)
        except VerificationError:
            return None
        if user is None or not user.active:
            return None
        return self._start_session(user)

    def sign_in_without_password(self, username: str) -> tuple[str, Actor] | None:
        """Start a session for the demo. Only a viewer can do this."""
        with self._sessions() as session:
            user = session.get(UserRow, username)
        if user is None or not user.active or user.role != "viewer":
            return None
        return self._start_session(user)

    def _start_session(self, user: UserRow) -> tuple[str, Actor]:
        token = secrets.token_urlsafe(32)
        with self._sessions.begin() as session:
            session.execute(delete(SessionRow).where(SessionRow.expires_at <= func.now()))
            session.add(
                SessionRow(
                    token_hash=token_hash(token),
                    username=user.username,
                    expires_at=func.now() + SESSION_LENGTH,
                )
            )
        return token, _actor(user)

    def who_is(self, token: str) -> Actor | None:
        """Return the user of a session that is still valid."""
        with self._sessions() as session:
            user = session.scalar(
                select(UserRow)
                .join(SessionRow, SessionRow.username == UserRow.username)
                .where(
                    SessionRow.token_hash == token_hash(token),
                    SessionRow.expires_at > func.now(),
                    UserRow.active,
                )
            )
        return _actor(user) if user else None

    def sign_out(self, token: str) -> None:
        """End one session."""
        with self._sessions.begin() as session:
            session.execute(delete(SessionRow).where(SessionRow.token_hash == token_hash(token)))


def _actor(user: UserRow) -> Actor:
    return Actor(user.username, "reviewer" if user.role == "reviewer" else "viewer")


def _hash(password: str) -> str:
    if len(password) < MIN_PASSWORD_LENGTH:
        raise AuthError(f"a password needs at least {MIN_PASSWORD_LENGTH} characters")
    if len(password) > _MAX_PASSWORD_LENGTH:
        raise AuthError(f"a password has at most {_MAX_PASSWORD_LENGTH} characters")
    return _hasher.hash(password)


def token_hash(token: str) -> str:
    """A token is random and long, so a fast hash is enough here."""
    return hashlib.sha256(token.encode()).hexdigest()
