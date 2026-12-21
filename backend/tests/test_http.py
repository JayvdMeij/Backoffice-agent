import httpx2
import pytest

from draftline.core.http import (
    HostNotAllowedError,
    ResponseTooLargeError,
    outbound_client,
    read_limited,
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
