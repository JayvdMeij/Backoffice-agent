"""The real Claude API."""

import math

import anthropic
from anthropic.types import MessageParam, OutputConfigParam

from draftline.core.http import HostNotAllowedError, outbound_client
from draftline.core.llm.errors import AccountError, ApiCallError
from draftline.core.llm.request import LlmReply, LlmRequest

# Token counts from the API are an estimate, so the reservation gets some room.
_COUNT_MARGIN = 1.1


def _messages(request: LlmRequest) -> list[MessageParam]:
    return [{"role": "user", "content": request.user}]


def _output_config(request: LlmRequest) -> OutputConfigParam:
    return {
        "effort": request.effort,
        "format": {"type": "json_schema", "schema": dict(request.output_schema)},
    }


MODEL_HOSTS = ("api.anthropic.com",)


class AnthropicBackend:
    """Sends requests to Claude. The SDK handles retries and reads the API key."""

    costs_money = True

    def __init__(self, client: anthropic.Anthropic | None = None) -> None:
        self._client = client or anthropic.Anthropic(
            http_client=outbound_client(MODEL_HOSTS), timeout=180.0, max_retries=2
        )

    def max_input_tokens(self, request: LlmRequest) -> int:
        """Ask the API to count the tokens. This call is free."""
        try:
            count = self._client.messages.count_tokens(
                model=request.model,
                system=request.system,
                messages=_messages(request),
                output_config=_output_config(request),
                thinking={"type": "adaptive"},
            )
        except anthropic.AnthropicError as error:
            raise _translate(error) from error
        except TypeError as error:
            # The SDK reports missing credentials as a TypeError on the first call.
            if "authentication" not in str(error):
                raise
            raise AccountError("no API key; set ANTHROPIC_API_KEY") from None
        return math.ceil(count.input_tokens * _COUNT_MARGIN)

    def send(self, request: LlmRequest) -> LlmReply:
        """Send one request."""
        try:
            message = self._client.messages.create(
                model=request.model,
                max_tokens=request.max_tokens,
                system=request.system,
                messages=_messages(request),
                output_config=_output_config(request),
                thinking={"type": "adaptive"},
            )
        except anthropic.AnthropicError as error:
            raise _translate(error) from error
        return LlmReply(
            text="".join(block.text for block in message.content if block.type == "text"),
            stop_reason=message.stop_reason or "unknown",
            refusal_category=message.stop_details.category if message.stop_details else None,
            input_tokens=message.usage.input_tokens,
            output_tokens=message.usage.output_tokens,
        )


def _translate(error: anthropic.AnthropicError) -> ApiCallError:
    """Keep the kind of error and the request id, not the message: it can quote our input."""
    if isinstance(error.__cause__, HostNotAllowedError):
        return AccountError(str(error.__cause__))
    if isinstance(error, anthropic.APIStatusError):
        if "credit balance is too low" in str(error):
            return AccountError("the API account has no credit left")
        if isinstance(error, anthropic.AuthenticationError | anthropic.PermissionDeniedError):
            return AccountError(f"{type(error).__name__} (status {error.status_code})")
        return ApiCallError(
            f"{type(error).__name__} (status {error.status_code}, request {error.request_id})",
            may_be_billed=False,
        )
    # No answer, for example a timeout: the request may still have run.
    return ApiCallError(type(error).__name__, may_be_billed=True)
