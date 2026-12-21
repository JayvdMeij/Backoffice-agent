import httpx2
import pytest

from draftline.core.http import (
    HostNotAllowedError,
    PublicAddressTransport,
    ResponseTooLargeError,
    is_public,
    outbound_client,
    read_limited,
    resolve,
)


def client(handler: httpx2.MockTransport) -> httpx2.Client:
    return outbound_client(["good.example"], transport=handler)


OK = httpx2.MockTransport(lambda _: httpx2.Response(200, text="fine"))


def test_an_allowed_host_works() -> None:
    assert client(OK).get("https://good.example/x").text == "fine"


@pytest.mark.parametrize(
    "url",
    [
        "http://good.example/",
        "https://good.example:8443/",
        "https://evil.example/",
        "https://good.example.evil.example/",
        "https://sub.good.example/",
        "https://good.example@evil.example/",
        "https://127.0.0.1/",
        "https://169.254.169.254/latest/meta-data",
        "https://[::1]/",
    ],
)
def test_anything_else_is_refused(url: str) -> None:
    with pytest.raises(HostNotAllowedError):
        client(OK).get(url)


def test_a_redirect_is_not_followed() -> None:
    redirect = httpx2.MockTransport(
        lambda _: httpx2.Response(302, headers={"location": "https://evil.example/"})
    )

    assert client(redirect).get("https://good.example/").status_code == 302


def test_even_a_followed_redirect_cannot_leave_the_allowlist() -> None:
    redirect = httpx2.MockTransport(
        lambda _: httpx2.Response(302, headers={"location": "https://evil.example/"})
    )

    with pytest.raises(HostNotAllowedError):
        client(redirect).get("https://good.example/", follow_redirects=True)


def test_a_proxy_from_the_environment_does_not_skip_the_check(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:9")

    with pytest.raises(HostNotAllowedError):
        client(OK).get("https://evil.example/")


def test_a_large_answer_is_cut_off() -> None:
    big = httpx2.MockTransport(lambda _: httpx2.Response(200, content=b"x" * 1000))

    with (
        client(big).stream("GET", "https://good.example/") as response,
        pytest.raises(ResponseTooLargeError),
    ):
        read_limited(response, 999)
    with client(big).stream("GET", "https://good.example/") as response:
        assert len(read_limited(response, 1000)) == 1000


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.0.0.5",
        "172.16.0.1",
        "192.168.1.1",
        "169.254.169.254",
        "100.64.0.1",
        "0.0.0.0",  # noqa: S104
        "224.0.0.1",
        "::1",
        "::",
        "fe80::1",
        "fd00::1",
        "::ffff:127.0.0.1",
        "::ffff:10.0.0.5",
        "2002:7f00:1::",
        "64:ff9b::a00:5",
    ],
)
def test_internal_addresses_are_recognised(address: str) -> None:
    assert not is_public(address)


@pytest.mark.parametrize("address", ["8.8.8.8", "2606:4700::1", "::ffff:8.8.8.8"])
def test_public_addresses_are_recognised(address: str) -> None:
    assert is_public(address)


class Network(httpx2.BaseTransport):
    """Remembers the addresses it had to connect to."""

    def __init__(self, unreachable: str = "") -> None:
        self.requests: list[httpx2.Request] = []
        self._unreachable = unreachable

    def handle_request(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if request.url.host == self._unreachable:
            raise httpx2.ConnectError("no route")
        return httpx2.Response(200, text="fine")


def through(network: Network, *addresses: str) -> httpx2.Client:
    transport = PublicAddressTransport(network, lambda _: list(addresses))
    return outbound_client(["good.example"], transport=transport)


@pytest.mark.parametrize("addresses", [["127.0.0.1"], ["8.8.8.8", "10.0.0.5"], []])
def test_a_good_name_with_an_internal_address_is_refused(addresses: list[str]) -> None:
    network = Network()

    with pytest.raises(HostNotAllowedError, match="internal address"):
        through(network, *addresses).get("https://good.example/")

    assert network.requests == []


def test_it_connects_to_the_checked_address_and_keeps_the_name() -> None:
    network = Network()

    through(network, "8.8.8.8").get("https://good.example/x?y=1")

    [request] = network.requests
    assert str(request.url) == "https://8.8.8.8/x?y=1"
    assert request.headers["host"] == "good.example"
    assert request.extensions["sni_hostname"] == "good.example"


def test_it_tries_the_next_address() -> None:
    network = Network(unreachable="2606:4700::1")

    assert through(network, "2606:4700::1", "8.8.8.8").get("https://good.example/").text == "fine"


def test_an_unknown_host_is_a_connection_error() -> None:
    def no_dns(_: str) -> list[str]:
        raise OSError

    transport = PublicAddressTransport(Network(), no_dns)

    with pytest.raises(httpx2.ConnectError):
        outbound_client(["good.example"], transport=transport).get("https://good.example/")


def test_ipv4_comes_first(monkeypatch: pytest.MonkeyPatch) -> None:
    found = [(0, 0, 0, "", (a, 443)) for a in ("2606:4700::1", "8.8.8.8", "8.8.8.8")]
    monkeypatch.setattr("socket.getaddrinfo", lambda *_, **__: found)

    assert resolve("good.example") == ["8.8.8.8", "2606:4700::1"]
