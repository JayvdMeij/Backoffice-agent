"""Outgoing HTTP, only to hosts we chose ourselves."""

from collections.abc import Collection

import httpx2


class HostNotAllowedError(Exception):
    """Something tried to reach a host that is not on the allowlist."""


class ResponseTooLargeError(Exception):
    """The answer is larger than we are willing to read."""


class _AllowlistTransport(httpx2.BaseTransport):
    """Checks every single request, right before it would leave."""

    def __init__(self, hosts: Collection[str], inner: httpx2.BaseTransport) -> None:
        self._hosts = frozenset(hosts)
        self._inner = inner

    def handle_request(self, request: httpx2.Request) -> httpx2.Response:
        url = request.url
        if url.scheme != "https" or url.host not in self._hosts or url.port not in (None, 443):
            raise HostNotAllowedError(f"not allowed: {url.scheme}://{url.host}")
        return self._inner.handle_request(request)

    def close(self) -> None:
        self._inner.close()


def outbound_client(
    hosts: Collection[str], *, transport: httpx2.BaseTransport | None = None
) -> httpx2.Client:
    """Create a client for these hosts, over https and without following redirects.

    Proxy settings from the environment are ignored: a proxy would replace the
    transport that checks the host.
    """
    return httpx2.Client(
        transport=_AllowlistTransport(hosts, transport or httpx2.HTTPTransport()),
        timeout=30.0,
        follow_redirects=False,
        trust_env=False,
    )


def read_limited(response: httpx2.Response, max_bytes: int) -> bytes:
    """Read a streamed answer, but stop when it gets too large."""
    parts: list[bytes] = []
    size = 0
    for part in response.iter_bytes():
        size += len(part)
        if size > max_bytes:
            raise ResponseTooLargeError(f"the answer is larger than {max_bytes} bytes")
        parts.append(part)
    return b"".join(parts)
