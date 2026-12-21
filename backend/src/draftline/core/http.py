"""Outgoing HTTP, only to hosts we chose ourselves."""

import socket
from collections.abc import Callable, Collection
from ipaddress import IPv4Address, IPv6Address, ip_address, ip_network

import httpx2

_NAT64 = ip_network("64:ff9b::/96")


class HostNotAllowedError(Exception):
    """Something tried to reach a host that is not on the allowlist, or an internal address."""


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


def resolve(host: str) -> list[str]:
    """Ask DNS for the addresses of a host. IPv4 first: a broken IPv6 network answers slowly."""
    found = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    addresses = dict.fromkeys(str(entry[4][0]) for entry in found)
    return sorted(addresses, key=lambda address: ":" in address)


def is_public(address: str) -> bool:
    """Tell whether an address is on the public internet, also when it is wrapped in IPv6."""
    ip: IPv4Address | IPv6Address = ip_address(address)
    if isinstance(ip, IPv6Address):
        inner = ip.ipv4_mapped or ip.sixtofour
        if inner is None and ip in _NAT64:
            inner = IPv4Address(int(ip) & 0xFFFFFFFF)
        if inner is not None:
            ip = inner
    return ip.is_global and not ip.is_multicast


class PublicAddressTransport(httpx2.BaseTransport):
    """Looks up the host, checks every address and connects to one it checked.

    Checking first and then connecting by name would ask DNS twice, and the second answer
    could be an internal address. The certificate is still checked for the name.
    """

    def __init__(
        self, inner: httpx2.BaseTransport, resolve: Callable[[str], list[str]] = resolve
    ) -> None:
        self._inner = inner
        self._resolve = resolve

    def handle_request(self, request: httpx2.Request) -> httpx2.Response:
        host = request.url.host
        try:
            addresses = self._resolve(host)
        except OSError:
            raise httpx2.ConnectError(f"cannot find {host}", request=request) from None
        if not addresses or not all(is_public(address) for address in addresses):
            raise HostNotAllowedError(f"not allowed: {host} points to an internal address")
        for address in addresses[:-1]:
            try:
                return self._send(request, address)
            except (httpx2.ConnectError, httpx2.ConnectTimeout):
                continue  # For example IPv6 on a network without it.
        return self._send(request, addresses[-1])

    def _send(self, request: httpx2.Request, address: str) -> httpx2.Response:
        pinned = httpx2.Request(
            request.method,
            request.url.copy_with(host=address),
            headers=request.headers,
            stream=request.stream,
            extensions={**request.extensions, "sni_hostname": request.url.host},
        )
        return self._inner.handle_request(pinned)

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
        transport=_AllowlistTransport(
            hosts, transport or PublicAddressTransport(httpx2.HTTPTransport(trust_env=False))
        ),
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
