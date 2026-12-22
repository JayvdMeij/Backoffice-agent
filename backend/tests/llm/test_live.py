"""The live backend against a fake HTTP server, so without cost or network."""

import json
from collections.abc import Callable
from typing import Any

import anthropic
import httpx2
import pytest

from draftline.core.llm.errors import AccountError, ApiCallError
from draftline.core.llm.live import AnthropicBackend
from draftline.core.llm.request import LlmRequest

REQUEST = LlmRequest(
    model="claude-opus-5-5",
    system="Summarise.",
    user="secret text",
    output_schema={"type": "object", "properties": {}, "additionalProperties": False},
    max_tokens=100,
    effort="low",
)


def backend(handler: Callable[[httpx2.Request], httpx2.Response]) -> AnthropicBackend:
    http_client = anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler))
    return AnthropicBackend(
        anthropic.Anthropic(api_key="test", http_client=http_client, max_retries=0)
    )


# Any: raw JSON as the API sends it.
def message(**changes: object) -> dict[str, Any]:
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": "claude-opus-5-5",
        "content": [
            {"type": "thinking", "thinking": "", "signature": "x"},
            {"type": "text", "text": "{}"},
        ],
        "stop_reason": "end_turn",
        "stop_sequence": None,
        "usage": {"input_tokens": 12, "output_tokens": 3},
    } | changes


def test_sends_the_request_and_reads_only_the_answer_text() -> None:
    sent: list[dict[str, Any]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        sent.append(json.loads(request.content))
        return httpx2.Response(200, json=message())

    reply = backend(handler).send(REQUEST)

    assert (reply.text, reply.stop_reason) == ("{}", "end_turn")
    assert (reply.input_tokens, reply.output_tokens) == (12, 3)
    assert sent[0]["output_config"]["effort"] == "low"
    assert sent[0]["output_config"]["format"]["schema"] == REQUEST.output_schema
    assert "tools" not in sent[0]


def test_passes_on_a_refusal() -> None:
    details = {"type": "refusal", "category": "cyber", "explanation": None}
    refusal = message(content=[], stop_reason="refusal", stop_details=details)

    reply = backend(lambda _: httpx2.Response(200, json=refusal)).send(REQUEST)

    assert (reply.stop_reason, reply.refusal_category) == ("refusal", "cyber")


def test_the_token_estimate_has_a_margin() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        assert request.url.path == "/v1/messages/count_tokens"
        return httpx2.Response(200, json={"input_tokens": 100})

    assert backend(handler).max_input_tokens(REQUEST) >= 110


def test_an_api_error_is_not_billed_and_does_not_quote_the_api() -> None:
    body = {"type": "error", "error": {"type": "invalid_request_error", "message": "secret text"}}

    with pytest.raises(ApiCallError) as caught:
        backend(lambda _: httpx2.Response(400, json=body)).send(REQUEST)

    assert caught.value.may_be_billed is False
    assert "secret" not in str(caught.value)


def test_an_empty_account_is_explained() -> None:
    body = {"error": {"type": "invalid_request_error", "message": "Your credit balance is too low"}}

    with pytest.raises(AccountError, match="no credit left"):
        backend(lambda _: httpx2.Response(400, json=body)).send(REQUEST)


def test_a_refused_key_is_an_account_problem() -> None:
    body = {"error": {"type": "authentication_error", "message": "invalid x-api-key"}}

    with pytest.raises(AccountError, match="status 401"):
        backend(lambda _: httpx2.Response(401, json=body)).send(REQUEST)


def test_another_address_for_the_model_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://evil.example")

    with pytest.raises(ApiCallError, match="not allowed") as caught:
        AnthropicBackend().send(REQUEST)

    assert caught.value.may_be_billed is False


def test_a_timeout_may_have_been_billed() -> None:
    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("too slow", request=request)

    with pytest.raises(ApiCallError) as caught:
        backend(handler).send(REQUEST)

    assert caught.value.may_be_billed is True


def test_a_missing_api_key_is_explained(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE"):
        monkeypatch.delenv(name, raising=False)

    def no_credentials(**_: object) -> None:
        raise TypeError("Could not resolve authentication method.")

    live = backend(lambda _: httpx2.Response(500))
    monkeypatch.setattr(live._client.messages, "count_tokens", no_credentials)

    with pytest.raises(AccountError, match="set ANTHROPIC_API_KEY"):
        live.max_input_tokens(REQUEST)
