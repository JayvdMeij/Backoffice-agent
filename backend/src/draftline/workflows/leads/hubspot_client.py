"""Client for HubSpot: finds companies and deals, and creates them for an approved lead.

Nothing that exists is ever changed, because a colleague may have edited it. Two custom
properties with a unique value make sure that a repeated request creates nothing twice.
"""

import time
from collections.abc import Callable, Iterable
from typing import Any, NamedTuple

import httpx2
from pydantic import BaseModel, Field, JsonValue, SecretStr, ValidationError

from draftline.core.http import outbound_client, read_limited
from draftline.core.redaction import redact_text
from draftline.workflows.leads.companies import Company, same_name, without_legal_form

HUBSPOT_HOSTS = ("api.hubapi.com",)
COMPANY_KEY = "draftline_company"
DEAL_KEY = "draftline_signal"

_URL = "https://api.hubapi.com"
_VERSION = "2026-09"
_DEAL_TO_COMPANY = 341
_MAX_BYTES = 5_000_000
_ATTEMPTS = 4
_CONFLICT = 409


class HubSpotError(Exception):
    """HubSpot did not do what we asked."""


class NotSureError(HubSpotError):
    """HubSpot holds several companies that this could be. A person has to choose."""


class Created(NamedTuple):
    """What an approved lead became."""

    deal_id: str
    company_id: str
    new_company: bool
    new_deal: bool


class _Record(BaseModel):
    id: str
    properties: dict[str, str | None] = Field(default_factory=dict)


class _Page(BaseModel):
    results: list[_Record]


class _Stage(BaseModel):
    id: str
    label: str
    order: int = Field(alias="displayOrder")


class _Pipeline(BaseModel):
    id: str
    order: int = Field(alias="displayOrder")
    stages: list[_Stage]


class _Pipelines(BaseModel):
    results: list[_Pipeline]


class HubSpotClient:
    """Talks to one HubSpot account."""

    def __init__(
        self,
        token: SecretStr,
        *,
        client: httpx2.Client | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._token = token
        self._client = client or outbound_client(HUBSPOT_HOSTS)
        self._sleep = sleep

    def create_lead(
        self, company: Company, *, signal: str, deal_name: str, description: str
    ) -> Created:
        """Create a deal and its company, unless they are already there."""
        deal = self._by_key("deals", DEAL_KEY, signal)
        found = self._find_company(company)
        if deal:
            # Someone may have linked it to another company since, and that is fine.
            return Created(deal.id, found.id if found else "", new_company=False, new_deal=False)
        company_id = found.id if found else self._create_company(company)
        pipeline = min(self._pipelines(), key=lambda pipeline: pipeline.order)
        stage = min(pipeline.stages, key=lambda stage: stage.order)
        deal_id = self._create(
            "deals",
            {
                "dealname": deal_name,
                "pipeline": pipeline.id,
                "dealstage": stage.id,
                "description": description,
                DEAL_KEY: signal,
            },
            DEAL_KEY,
            associations=[
                {
                    "to": {"id": company_id},
                    "types": [
                        {
                            "associationCategory": "HUBSPOT_DEFINED",
                            "associationTypeId": _DEAL_TO_COMPANY,
                        }
                    ],
                }
            ],
        )
        return Created(deal_id, company_id, new_company=found is None, new_deal=True)

    def deal_stage(self, deal_id: str) -> str | None:
        """Return the name of the stage a deal is in, or None when the deal is gone."""
        if not deal_id.isdigit():
            raise ValueError(f"not a deal id: {deal_id!r}")
        content = self._request("GET", f"/crm/objects/{_VERSION}/deals/{deal_id}", missing_ok=True)
        if content is None:
            return None
        stage = _read(_Record, content).properties.get("dealstage")
        labels = {s.id: s.label for pipeline in self._pipelines() for s in pipeline.stages}
        return labels.get(stage or "", stage or "(no stage)")

    def ensure_properties(self) -> list[str]:
        """Create our two properties when they are missing. Returns the new ones."""
        made = []
        for kind, group, name, label in (
            ("companies", "companyinformation", COMPANY_KEY, "Draftline company"),
            ("deals", "dealinformation", DEAL_KEY, "Draftline signal"),
        ):
            path = f"/crm/properties/{_VERSION}/{kind}"
            if self._request("GET", f"{path}/{name}", missing_ok=True) is None:
                body = {
                    "groupName": group,
                    "name": name,
                    "label": label,
                    "description": "Set by Draftline to recognise what it made. Do not change.",
                    "type": "string",
                    "fieldType": "text",
                    "hasUniqueValue": True,
                }
                self._request("POST", path, body)
                made.append(name)
        return made

    def first_stage(self) -> str:
        """Return the name of the stage a new deal starts in."""
        pipeline = min(self._pipelines(), key=lambda pipeline: pipeline.order)
        return min(pipeline.stages, key=lambda stage: stage.order).label

    def _find_company(self, company: Company) -> _Record | None:
        """Look for our own key first, and then for a company that someone else added."""
        if found := self._by_key("companies", COMPANY_KEY, company.key):
            return found
        body = {
            "query": without_legal_form(company.name) or company.name,
            "properties": ["name", COMPANY_KEY],
            "limit": 100,
        }
        content = self._request("POST", f"/crm/objects/{_VERSION}/companies/search", body)
        same = [
            record
            for record in _read(_Page, content).results
            if same_name(record.properties.get("name") or "", company.name)
            and _may_be(record.properties.get(COMPANY_KEY), company)
        ]
        if len(same) > 1:
            raise NotSureError(
                f"HubSpot has {len(same)} companies called {company.name!r}. Nothing was created. "
                "Merge them in HubSpot, and run this signal again."
            )
        return same[0] if same else None

    def _create_company(self, company: Company) -> str:
        properties = {"name": company.name, COMPANY_KEY: company.key}
        return self._create("companies", properties, COMPANY_KEY)

    def _create(
        self,
        kind: str,
        properties: dict[str, str],
        key: str,
        associations: Iterable[JsonValue] = (),
    ) -> str:
        """Create a record. After an unclear answer, look first whether it is there."""
        body: dict[str, JsonValue] = {"properties": {**properties}}
        if associations := [*associations]:
            body["associations"] = associations
        problem = ""
        for attempt in range(_ATTEMPTS):
            if attempt:
                self._sleep(2.0**attempt)
                if found := self._by_key(kind, key, properties[key]):
                    return found.id
            status, content = self._send("POST", f"/crm/objects/{_VERSION}/{kind}", body)
            if status in (200, 201):
                return _read(_Record, content).id
            problem = _explain(status, content)
            # A conflict: our earlier request did arrive, or another process was first.
            if status not in (0, _CONFLICT, 429) and status < 500:
                break
        raise HubSpotError(f"HubSpot did not create one of the {kind}: {problem}")

    def _by_key(self, kind: str, key: str, value: str) -> _Record | None:
        """Find a record by its unique value. Unlike a search, this also sees new records."""
        body: dict[str, JsonValue] = {
            "idProperty": key,
            "properties": ["name" if kind == "companies" else "dealname", key],
            "inputs": [{"id": value}],
        }
        content = self._request("POST", f"/crm/objects/{_VERSION}/{kind}/batch/read", body)
        records = _read(_Page, content).results
        return records[0] if records else None

    def _pipelines(self) -> list[_Pipeline]:
        content = self._request("GET", f"/crm/pipelines/{_VERSION}/deals")
        pipelines = [p for p in _read(_Pipelines, content).results if p.stages]
        if not pipelines:
            raise HubSpotError("the HubSpot account has no pipeline for deals")
        return pipelines

    def _request(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,  # Any: plain JSON.
        *,
        missing_ok: bool = False,
    ) -> bytes | None:
        """Send a request that is safe to repeat."""
        problem = ""
        for attempt in range(_ATTEMPTS):
            if attempt:
                self._sleep(2.0**attempt)
            status, content = self._send(method, path, body)
            if 200 <= status < 300:
                return content
            if status == 404 and missing_ok:
                return None
            problem = _explain(status, content)
            if status not in (0, 429) and status < 500:
                break
        raise HubSpotError(f"HubSpot did not answer {method} {path}: {problem}")

    def _send(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None,  # Any: plain JSON.
    ) -> tuple[int, bytes]:
        """Send one request. Status 0 means that no answer came back."""
        headers = {"authorization": f"Bearer {self._token.get_secret_value()}"}
        try:
            with self._client.stream(method, _URL + path, json=body, headers=headers) as response:
                return response.status_code, read_limited(response, _MAX_BYTES)
        except httpx2.TransportError as error:
            return 0, type(error).__name__.encode()


def _may_be(key: str | None, company: Company) -> bool:
    """Tell whether a company with the same name can be this one, given the key it has."""
    if not key or key.startswith("name:") or company.registration is None:
        return True
    return key == company.registration


def _read[ModelT: BaseModel](model: type[ModelT], content: bytes | None) -> ModelT:
    try:
        return model.model_validate_json(content or b"")
    except ValidationError as error:
        raise HubSpotError(
            f"unexpected answer from HubSpot: {error.error_count()} problems"
        ) from None


def _explain(status: int, content: bytes) -> str:
    """Say what went wrong. HubSpot explains it in the answer, for example a missing scope."""
    text = " ".join(content[:400].decode(errors="replace").split())
    return f"status {status}: {redact_text(text)}" if status else f"no answer ({text})"
