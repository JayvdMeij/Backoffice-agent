"""Client for TED, the official register of European public tenders.

Search and notices are public and need no key. Source: https://ted.europa.eu
"""

import re
import time
from collections.abc import Callable, Sequence
from datetime import date
from pathlib import Path
from typing import Any

import httpx2
from pydantic import BaseModel, Field, ValidationError

from draftline.core.http import outbound_client, read_limited

TED_HOSTS = ("api.ted.europa.eu", "ted.europa.eu")
PUBLICATION_NUMBER = re.compile(r"^\d{1,8}-\d{4}$")

_PAGE_SIZE = 250  # The maximum of the API.
_MAX_BYTES = 10_000_000
_ATTEMPTS = 3
# The published limit is 600 notices in 6 minutes, but 8 quick downloads already gave
# "429 Too Many Requests" (see docs/journal.md). So: one at a time, and slowly.
_SECONDS_BETWEEN_REQUESTS = 2.0
_SECONDS_AFTER_REFUSAL = 20.0


class TedError(Exception):
    """TED did not give a usable answer."""


class _Hit(BaseModel):
    number: str = Field(alias="publication-number", pattern=PUBLICATION_NUMBER.pattern)
    procedure: str | None = Field(alias="procedure-identifier", default=None)

    @property
    def order(self) -> tuple[int, int]:
        """Year and number: numbers go up during the year."""
        number, year = self.number.split("-")
        return int(year), int(number)


class _SearchResult(BaseModel):
    notices: list[_Hit]
    total: int = Field(alias="totalNoticeCount")


class TedClient:
    """Searches notices and downloads them, politely and at most once."""

    def __init__(
        self,
        cache: Path,
        *,
        client: httpx2.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._cache = cache / "ted"
        self._client = client or outbound_client(TED_HOSTS)
        self._sleep = sleep
        self._clock = clock
        self._last_request: float | None = None

    def search(
        self,
        *,
        cpv: Sequence[str],
        countries: Sequence[str],
        since: date,
        until: date,
        kind: str,
        newest_only: bool = True,
    ) -> list[str]:
        """Return publication numbers, newest first.

        ``kind`` is the type of notice: ``cn-standard`` for a tender, ``can-standard`` for a
        contract that was awarded. With ``newest_only`` only the newest notice of a tender
        counts, because a correction is published as a new notice. Awards need all of them:
        one framework contract can be awarded in several rounds.
        """
        query = (
            f"classification-cpv IN ({' '.join(cpv)}) "
            f"AND place-of-performance IN ({' '.join(countries)}) "
            f"AND notice-type IN ({kind}) "
            f"AND publication-date >= {since:%Y%m%d} AND publication-date <= {until:%Y%m%d} "
            "SORT BY publication-date DESC"
        )
        hits: list[_Hit] = []
        page = 1
        while True:
            result = self._search_page(query, page)
            hits += result.notices
            if not result.notices or len(hits) >= result.total:
                break
            page += 1
        # TED sorts on one field only, so notices from the same day come in any order.
        newest: dict[str, str] = {}
        for hit in sorted(hits, key=lambda hit: hit.order, reverse=True):
            newest.setdefault((newest_only and hit.procedure) or hit.number, hit.number)
        return list(newest.values())

    def _search_page(self, query: str, page: int) -> _SearchResult:
        body = {
            "query": query,
            "fields": ["publication-number", "procedure-identifier"],
            "limit": _PAGE_SIZE,
            "page": page,
            "scope": "ALL",
        }
        content = self._request("POST", "https://api.ted.europa.eu/v3/notices/search", json=body)
        try:
            return _SearchResult.model_validate_json(content)
        except ValidationError as error:
            raise TedError(f"unexpected search result: {error.error_count()} problems") from None

    def notice_xml(self, number: str) -> bytes:
        """Return the XML of a notice. A published notice never changes, so it is cached."""
        if not PUBLICATION_NUMBER.match(number):
            raise ValueError(f"not a publication number: {number!r}")
        path = self._cache / f"{number}.xml"
        if path.exists():
            return path.read_bytes()
        # We build the address ourselves. Links inside a notice are never opened.
        content = self._request("GET", f"https://ted.europa.eu/en/notice/{number}/xml")
        self._cache.mkdir(parents=True, exist_ok=True)
        unfinished = path.with_suffix(".tmp")
        unfinished.write_bytes(content)
        unfinished.replace(path)
        return content

    # Any: the search body is plain JSON.
    def _request(self, method: str, url: str, json: dict[str, Any] | None = None) -> bytes:
        problem = ""
        for attempt in range(_ATTEMPTS):
            self._wait(attempt)
            try:
                with self._client.stream(method, url, json=json) as response:
                    if response.status_code == httpx2.codes.OK:
                        return read_limited(response, _MAX_BYTES)
                    problem = f"status {response.status_code}"
                    if response.status_code == httpx2.codes.BAD_REQUEST:
                        # TED explains what is wrong with our own query.
                        reason = read_limited(response, _MAX_BYTES)[:300]
                        problem += f": {reason.decode(errors='replace')}"
                    retry = response.status_code == 429 or response.status_code >= 500
            except httpx2.TransportError as error:
                problem = type(error).__name__
                retry = True
            if not retry:
                break
        raise TedError(f"TED did not answer {method} {url}: {problem}")

    def _wait(self, attempt: int) -> None:
        pause = _SECONDS_AFTER_REFUSAL * attempt
        if self._last_request is not None:
            since_last = self._clock() - self._last_request
            pause = max(pause, _SECONDS_BETWEEN_REQUESTS - since_last)
        if pause > 0:
            self._sleep(pause)
        self._last_request = self._clock()
