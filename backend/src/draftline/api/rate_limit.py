"""Limit how many requests one user or one address can send per minute."""

import math
import time
from collections import OrderedDict, deque
from collections.abc import Callable
from ipaddress import IPv6Address, ip_address, ip_network

from starlette.concurrency import run_in_threadpool
from starlette.requests import HTTPConnection
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from draftline.core.approval import Actor

_WINDOW_SECONDS = 60.0

Identify = Callable[[HTTPConnection], Actor | None]


class RateLimitMiddleware:
    """Counts requests in memory, so per process.

    A signed-in user has a limit of their own, because the dashboard sends the requests of
    all users from one address. Everyone else is counted by the address of the connection, also
    with a cookie that is not valid. ``X-Forwarded-For`` is ignored, because anyone can put
    anything in it.
    """

    def __init__(
        self,
        app: ASGIApp,
        per_minute: int,
        *,
        per_user: int = 0,
        identify: Identify = lambda _: None,
        clock: Callable[[], float] = time.monotonic,
        max_clients: int = 10_000,
    ) -> None:
        self._app = app
        self._per_minute = per_minute
        self._per_user = per_user
        self._identify = identify
        self._clock = clock
        self._max_clients = max_clients
        self._recent: OrderedDict[str, deque[float]] = OrderedDict()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Pass the request on, or answer 429."""
        if scope["type"] == "http":
            actor = await run_in_threadpool(self._identify, HTTPConnection(scope))
            scope.setdefault("state", {})["actor"] = actor
            wait = (
                self._seconds_to_wait(f"user {actor.user_id}", self._per_user)
                if actor
                else self._seconds_to_wait(_client(scope), self._per_minute)
            )
            if wait:
                response = JSONResponse(
                    {"detail": "Too many requests"}, 429, headers={"Retry-After": str(wait)}
                )
                await response(scope, receive, send)
                return
        await self._app(scope, receive, send)

    def _seconds_to_wait(self, client: str, limit: int) -> int:
        now = self._clock()
        recent = self._recent.setdefault(client, deque())
        self._recent.move_to_end(client)
        if len(self._recent) > self._max_clients:
            self._recent.popitem(last=False)  # The client we have not heard from the longest.
        while recent and now - recent[0] >= _WINDOW_SECONDS:
            recent.popleft()
        if len(recent) >= limit:
            return max(1, math.ceil(recent[0] + _WINDOW_SECONDS - now))
        recent.append(now)
        return 0


def _client(scope: Scope) -> str:
    host = scope["client"][0] if scope.get("client") else "unknown"
    try:
        address = ip_address(host)
    except ValueError:
        return str(host)
    if isinstance(address, IPv6Address):
        # One IPv6 customer gets a whole /64, so separate addresses would each get a limit.
        return str(ip_network((address, 64), strict=False))
    return str(address)
