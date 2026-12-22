"""A HubSpot that lives in memory. It enforces unique values, like the real one."""

import json
from typing import Any

import httpx2
from pydantic import SecretStr

from draftline.core.http import outbound_client
from draftline.workflows.leads.hubspot_client import HUBSPOT_HOSTS, HubSpotClient

TOKEN = "pat-secret-token"
UNIQUE = {"companies": "draftline_company", "deals": "draftline_signal"}
# Any: JSON as HubSpot sends it.
Json = dict[str, Any]


class FakeHubSpot:
    """Answers the few requests that our client makes."""

    def __init__(self) -> None:
        self.records: dict[str, list[Json]] = {"companies": [], "deals": []}
        self.properties: list[str] = []
        self.requests: list[httpx2.Request] = []
        self.failures: list[int | Exception] = []
        """Answers for the next requests, instead of the real ones."""
        self.lose_answer = False
        """Carry out the next create, but let the connection break before the answer."""
        self.pauses: list[float] = []
        self.client = HubSpotClient(
            SecretStr(TOKEN),
            client=outbound_client(HUBSPOT_HOSTS, transport=httpx2.MockTransport(self._answer)),
            sleep=self.pauses.append,
        )

    def add(self, kind: str, **properties: str) -> str:
        record = {"id": str(len(self.records[kind]) + 101), "properties": properties}
        self.records[kind].append(record)
        return str(record["id"])

    @property
    def writes(self) -> list[Json]:
        """What was sent to create something."""
        return [
            json.loads(request.content)
            for request in self.requests
            if request.method == "POST" and request.url.path.endswith(("/companies", "/deals"))
        ]

    def _answer(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append(request)
        if self.failures:
            failure = self.failures.pop(0)
            if isinstance(failure, Exception):
                raise failure
            return httpx2.Response(failure, json={"message": "no, ask anna@example.com"})
        assert request.headers["authorization"] == f"Bearer {TOKEN}"
        body = json.loads(request.content) if request.content else {}
        parts = request.url.path.strip("/").split("/")
        if parts[1] == "pipelines":
            return httpx2.Response(200, json=PIPELINES)
        if parts[1] == "properties":
            return self._property(request.method, parts, body)
        return self._object(parts[3], parts[4:], request.method, body)

    def _property(self, method: str, parts: list[str], body: Json) -> httpx2.Response:
        if method == "POST":
            self.properties.append(body["name"])
            return httpx2.Response(201, json=body)
        return httpx2.Response(200 if parts[-1] in self.properties else 404, json={})

    def _object(self, kind: str, rest: list[str], method: str, body: Json) -> httpx2.Response:
        records = self.records[kind]
        if rest == ["search"]:
            word = body["query"].casefold()
            found = [r for r in records if word in r["properties"].get("name", "").casefold()]
            return httpx2.Response(200, json={"results": found})
        if rest == ["batch", "read"]:
            wanted = {item["id"] for item in body["inputs"]}
            found = [r for r in records if r["properties"].get(body["idProperty"]) in wanted]
            # HubSpot answers 207 when it did not find everything.
            return httpx2.Response(200 if found else 207, json={"results": found})
        if method == "GET":
            found = [r for r in records if r["id"] == rest[0]]
            return httpx2.Response(200 if found else 404, json=found[0] if found else {})
        key = UNIQUE[kind]
        if any(r["properties"].get(key) == body["properties"][key] for r in records):
            return httpx2.Response(409, json={"message": "already exists"})
        record = {"id": self.add(kind, **body["properties"]), "properties": body["properties"]}
        if self.lose_answer:
            self.lose_answer = False
            raise httpx2.ReadTimeout("no answer")
        return httpx2.Response(201, json=record)


PIPELINES = {
    "results": [
        {
            "id": "default",
            "displayOrder": 0,
            "stages": [
                {"id": "won", "label": "Closed won", "displayOrder": 5},
                {"id": "new", "label": "Appointment scheduled", "displayOrder": 0},
            ],
        }
    ]
}
