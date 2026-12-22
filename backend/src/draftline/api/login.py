"""Sign in, sign out and ask who you are."""

import time
from collections import OrderedDict, deque
from collections.abc import Callable
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import Field

from draftline.api.sessions import COOKIE, AccountsDep, AppSettings, SignedIn
from draftline.core.approval import Actor
from draftline.core.auth import SESSION_LENGTH
from draftline.core.config import Settings
from draftline.core.demo import DEMO_USER
from draftline.core.models import StrictModel

router = APIRouter()


class Credentials(StrictModel):
    """What someone types to sign in."""

    username: Annotated[str, Field(min_length=1, max_length=64)]
    password: Annotated[str, Field(min_length=1, max_length=200)]


class Me(StrictModel):
    """The signed-in user."""

    username: str
    role: Literal["reviewer", "viewer"]


class LoginThrottle:
    """Refuses a name for a while after too many wrong passwords. In memory, per process."""

    def __init__(
        self,
        attempts: int = 5,
        seconds: float = 300,
        *,
        clock: Callable[[], float] = time.monotonic,
        max_names: int = 10_000,
    ) -> None:
        self._attempts = attempts
        self._seconds = seconds
        self._clock = clock
        self._max_names = max_names
        self._failures: OrderedDict[str, deque[float]] = OrderedDict()

    def blocked(self, username: str) -> bool:
        """Tell whether this name has to wait. The same for names that do not exist."""
        recent = self._failures.get(username, deque())
        while recent and self._clock() - recent[0] >= self._seconds:
            recent.popleft()
        return len(recent) >= self._attempts

    def failed(self, username: str) -> None:
        """Remember a wrong password."""
        self._failures.setdefault(username, deque(maxlen=self._attempts)).append(self._clock())
        self._failures.move_to_end(username)
        if len(self._failures) > self._max_names:
            self._failures.popitem(last=False)

    def succeeded(self, username: str) -> None:
        """Forget the failures of someone who got in."""
        self._failures.pop(username, None)


@router.post("/login")
def login(
    credentials: Credentials,
    request: Request,
    response: Response,
    accounts: AccountsDep,
    settings: AppSettings,
) -> Me:
    """Start a session and put its code in a cookie."""
    throttle: LoginThrottle = request.app.state.login_throttle
    if throttle.blocked(credentials.username):
        raise HTTPException(429, "too many wrong passwords, try again in a few minutes")
    found = accounts.sign_in(credentials.username, credentials.password)
    if found is None:
        throttle.failed(credentials.username)
        raise HTTPException(401, "wrong username or password")
    throttle.succeeded(credentials.username)
    return _signed_in(found, response, settings)


# Only added to the API in demo mode.
def demo_login(response: Response, accounts: AccountsDep, settings: AppSettings) -> Me:
    """Let a visitor look around without a password."""
    found = accounts.sign_in_without_password(DEMO_USER)
    if found is None:
        raise HTTPException(503, "the demo is not ready yet")
    return _signed_in(found, response, settings)


def _signed_in(session: tuple[str, Actor], response: Response, settings: Settings) -> Me:
    token, actor = session
    response.set_cookie(
        COOKIE,
        token,
        max_age=int(SESSION_LENGTH.total_seconds()),
        httponly=True,
        samesite="strict",
        # Without https a browser would drop a secure cookie, and local use has no https.
        secure=settings.environment == "production",
    )
    return Me(username=actor.user_id, role=actor.role)


@router.post("/logout", status_code=204)
def logout(request: Request, response: Response, actor: SignedIn, accounts: AccountsDep) -> None:
    """End this session."""
    accounts.sign_out(request.cookies[COOKIE])
    response.delete_cookie(COOKIE, httponly=True, samesite="strict")


@router.get("/me")
def me(actor: SignedIn) -> Me:
    """Return the signed-in user."""
    return Me(username=actor.user_id, role=actor.role)
