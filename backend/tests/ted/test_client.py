import json
from collections.abc import Callable
from datetime import date
from pathlib import Path

import httpx2
import pytest

from draftline.core.http import outbound_client
from draftline.ted.client import TED_HOSTS, TedClient, TedError


class Server:
    """Fakes TED, and a clock that only moves when someone sleeps."""

    def __init__(self, tmp_path: Path, *answers: httpx2.Response | Exception) -> None:
        self.requests: list[httpx2.Request] = []
        self.pauses: list[float] = []
        self._answers = list(answers)
        self._now = 0.0
        self.ted = TedClient(
            tmp_path,
            client=outbound_client(TED_HOSTS, transport=httpx2.MockTransport(self._answer)),
            sleep=self._sleep,
            clock=lambda: self._now,
        )

    def _answer(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        answer = self._answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def _sleep(self, seconds: float) -> None:
        self.pauses.append(seconds)
        self._now += seconds


def ok(content: bytes = b"<xml/>") -> httpx2.Response:
    return httpx2.Response(200, content=content)


def hits(*pairs: tuple[str, str | None], total: int | None = None) -> httpx2.Response:
    notices = [{"publication-number": n, "procedure-identifier": p} for n, p in pairs]
    return httpx2.Response(
        200, json={"notices": notices, "totalNoticeCount": len(pairs) if total is None else total}
    )


def search(server: Server) -> list[str]:
    return server.ted.search(
        cpv=["42122000"],
        countries=["NLD"],
        since=date(2026, 12, 1),
        until=date(2026, 12, 21),
        kind="cn-standard",
    )


def test_a_notice_is_downloaded_once(tmp_path: Path) -> None:
    server = Server(tmp_path, ok())

    assert server.ted.notice_xml("886473-2026") == server.ted.notice_xml("886473-2026")

    assert [str(r.url) for r in server.requests] == [
        "https://ted.europa.eu/en/notice/886473-2026/xml"
    ]


@pytest.mark.parametrize("number", ["../secret", "1-2026/../..", "886473-2026?x", "", "x"])
def test_only_a_real_number_becomes_a_url(tmp_path: Path, number: str) -> None:
    server = Server(tmp_path)

    with pytest.raises(ValueError, match="not a publication number"):
        server.ted.notice_xml(number)


def test_requests_are_spread_out(tmp_path: Path) -> None:
    server = Server(tmp_path, ok(), ok(), ok())

    for number in ("1-2026", "2-2026", "3-2026"):
        server.ted.notice_xml(number)

    assert server.pauses == [2.0, 2.0]


@pytest.mark.parametrize(
    "refusal",
    [
        lambda: httpx2.Response(429),
        lambda: httpx2.Response(503),
        lambda: httpx2.ReadTimeout("slow"),
    ],
)
def test_a_refusal_is_retried_after_a_long_pause(
    tmp_path: Path, refusal: Callable[[], httpx2.Response | Exception]
) -> None:
    server = Server(tmp_path, refusal(), refusal(), ok())

    assert server.ted.notice_xml("1-2026") == b"<xml/>"

    assert server.pauses == [20.0, 40.0]


def test_it_gives_up_after_three_attempts(tmp_path: Path) -> None:
    server = Server(tmp_path, *(httpx2.Response(429) for _ in range(3)))

    with pytest.raises(TedError, match="status 429"):
        server.ted.notice_xml("1-2026")

    assert len(server.requests) == 3
    assert list(tmp_path.rglob("*.xml")) == []


@pytest.mark.parametrize("status", [302, 400, 404])
def test_other_problems_are_not_retried(tmp_path: Path, status: int) -> None:
    server = Server(tmp_path, httpx2.Response(status))

    with pytest.raises(TedError, match=f"status {status}"):
        server.ted.notice_xml("1-2026")

    assert len(server.requests) == 1


def test_only_the_newest_version_of_a_tender_counts(tmp_path: Path) -> None:
    server = Server(
        tmp_path,
        hits(
            ("9-2026", "A"), ("10-2026", "A"), ("2-2026", "B"), ("99-2025", "B"), ("4-2026", None)
        ),
    )

    assert search(server) == ["10-2026", "4-2026", "2-2026"]


def test_all_pages_are_read(tmp_path: Path) -> None:
    server = Server(tmp_path, hits(("2-2026", "A"), total=2), hits(("1-2026", "B"), total=2))

    assert search(server) == ["2-2026", "1-2026"]

    assert [json.loads(r.content)["page"] for r in server.requests] == [1, 2]
    query = json.loads(server.requests[0].content)["query"]
    assert "publication-date >= 20261201 AND publication-date <= 20261221" in query


def test_a_wrong_query_shows_the_explanation_of_ted(tmp_path: Path) -> None:
    server = Server(tmp_path, httpx2.Response(400, text="Syntax error at col 175"))

    with pytest.raises(TedError, match="Syntax error at col 175"):
        search(server)


def test_an_unexpected_answer_is_reported(tmp_path: Path) -> None:
    with pytest.raises(TedError, match="unexpected search result"):
        search(Server(tmp_path, ok(b'{"notices": [{"publication-number": "../x"}]}')))


def test_every_award_of_a_contract_can_be_asked_for(tmp_path: Path) -> None:
    server = Server(tmp_path, hits(("1-2026", "same"), ("2-2026", "same")))

    found = server.ted.search(
        cpv=["42122000"],
        countries=["NLD"],
        since=date(2026, 12, 1),
        until=date(2026, 12, 21),
        kind="can-standard",
        newest_only=False,
    )

    assert found == ["2-2026", "1-2026"]
    assert "can-standard" in json.loads(server.requests[0].content)["query"]
