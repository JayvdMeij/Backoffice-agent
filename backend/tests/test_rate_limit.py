from collections.abc import Callable

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from draftline.api.app import app
from draftline.api.rate_limit import RateLimitMiddleware
from draftline.core.approval import Actor


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


Connect = Callable[[str], TestClient]


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def connect(clock: Clock) -> Connect:
    tested = FastAPI()
    tested.add_api_route("/", lambda: "ok")
    limited = RateLimitMiddleware(tested, 3, clock=clock, max_clients=2)
    return lambda address: TestClient(limited, client=(address, 1234))


def statuses(client: TestClient, times: int, **headers: str) -> list[int]:
    return [client.get("/", headers=headers).status_code for _ in range(times)]


def test_one_client_is_limited_and_another_is_not(connect: Connect) -> None:
    assert statuses(connect("8.8.8.8"), 4) == [200, 200, 200, 429]
    assert statuses(connect("8.8.4.4"), 1) == [200]


def test_it_says_how_long_to_wait_and_then_works_again(connect: Connect, clock: Clock) -> None:
    client = connect("8.8.8.8")
    statuses(client, 3)
    clock.now = 45.5

    refused = client.get("/")
    clock.now = 60

    assert (refused.status_code, refused.headers["retry-after"]) == (429, "15")
    assert client.get("/").status_code == 200


def test_a_forwarded_address_does_not_help(connect: Connect) -> None:
    client = connect("8.8.8.8")
    statuses(client, 3)

    assert client.get("/", headers={"X-Forwarded-For": "1.1.1.1"}).status_code == 429


def test_the_address_from_the_dashboard_counts_only_when_we_trust_it(connect: Connect) -> None:
    client = connect("8.8.8.8")
    header = "X-Draftline-Visitor"

    assert statuses(client, 3) == [200] * 3
    assert statuses(client, 1, **{header: "1.1.1.1"}) == [429]

    tested = FastAPI()
    tested.add_api_route("/", lambda: "ok")
    trusting = TestClient(
        RateLimitMiddleware(tested, 1, trust_visitor_header=True), client=("8.8.8.8", 1)
    )
    assert statuses(trusting, 2, **{header: "1.1.1.1"}) == [200, 429]
    assert statuses(trusting, 1, **{header: "9.9.9.9"}) == [200]
    assert statuses(trusting, 2, **{header: "nonsense"}) == [200, 429], "counted by connection"


def test_one_ipv6_network_is_one_client(connect: Connect) -> None:
    statuses(connect("2606:4700::1"), 3)

    assert statuses(connect("2606:4700::2"), 1) == [429]


def test_the_memory_is_limited(connect: Connect) -> None:
    statuses(connect("8.8.8.8"), 3)
    for other in ("1.1.1.1", "9.9.9.9"):
        statuses(connect(other), 1)

    assert statuses(connect("8.8.8.8"), 1) == [200], "forgotten, because two others came after it"


def test_the_real_api_allows_60_requests_per_minute() -> None:
    client = TestClient(app, client=("203.0.113.9", 1))

    assert [client.get("/health").status_code for _ in range(61)] == [200] * 60 + [429]


def test_users_behind_one_address_have_their_own_limit() -> None:
    tested = FastAPI()
    tested.add_api_route("/", lambda: "ok")
    known = {"a": (Actor("anna", "viewer"), "anna"), "b": (Actor("bert", "viewer"), "bert")}
    limited = RateLimitMiddleware(
        tested, 1, per_user=2, identify=lambda c: known.get(c.headers.get("who", ""))
    )
    client = TestClient(limited, client=("8.8.8.8", 1))

    assert statuses(client, 3, who="a") == [200, 200, 429]
    assert statuses(client, 3, who="b") == [200, 200, 429]
    assert statuses(client, 2, who="made up") == [200, 429], "counted by address"
