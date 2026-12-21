"""Limit how many requests one client can send per minute."""

import math
import time
from collections import OrderedDict, deque
from collections.abc import Callable
from ipaddress import IPv6Address, ip_address, ip_network

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

_WINDOW_SECONDS = 60.0


class RateLimitMiddleware:
    """Counts requests in memory, so per process.

    The client is the address of the connection. ``X-Forwarded-For`` is ignored, because
    anyone can put anything in it.
    """

    def __init__(
        self,
        app: ASGIApp,
        per_minute: int,
        *,
        clock: Callable[[], float] = time.monotonic,
        max_clients: int = 10_000,
    ) -> None:
        self._app = app
        self._per_minute = per_minute
        self._clock = clock
        self._max_clients = max_clients
        self._recent: OrderedDict[str, deque[float]] = OrderedDict()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Pass the request on, or answer 429."""
        if scope["type"] == "http":
            wait = self._seconds_to_wait(_client(scope))
            if wait:
                response = JSONResponse(
                    {"detail": "Too many requests"}, 429, headers={"Retry-After": str(wait)}
                )
                await response(scope, receive, send)
                return
        await self._app(scope, receive, send)

    def _seconds_to_wait(self, client: str) -> int:
        now = self._clock()
        recent = self._recent.setdefault(client, deque())
        self._recent.move_to_end(client)
        if len(self._recent) > self._max_clients:
            self._recent.popitem(last=False)  # The client we have not heard from the longest.
        while recent and now - recent[0] >= _WINDOW_SECONDS:
            recent.popleft()
        if len(recent) >= self._per_minute:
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
