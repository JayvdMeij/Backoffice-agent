"""The one way for a workflow to call a model."""

import hashlib
import time
from collections.abc import Mapping, Sequence
from decimal import Decimal

from anthropic import transform_schema
from pydantic import BaseModel, JsonValue, ValidationError

from draftline.core.llm.budget import Budget
from draftline.core.llm.errors import (
    ApiCallError,
    InvalidOutputError,
    LlmError,
    RefusalError,
    TruncatedOutputError,
)
from draftline.core.llm.pricing import price_of
from draftline.core.llm.prompts import AgentSpec
from draftline.core.llm.request import Backend, LlmReply, LlmRequest
from draftline.core.llm.tools import check_tools, tool_allowlist
from draftline.core.llm.untrusted import UNTRUSTED_NOTICE, UntrustedData
from draftline.core.redaction import redact
from draftline.core.trace import StepRecord, Trace


class LlmClient:
    """Calls a model for one run: within budget, traced and with checked output."""

    def __init__(
        self,
        backend: Backend,
        model: str,
        budget: Budget,
        trace: Trace,
        *,
        allowlist: Mapping[str, frozenset[str]] | None = None,
    ) -> None:
        self._backend = backend
        self._model = model
        self._budget = budget
        self._trace = trace
        self._allowlist = tool_allowlist() if allowlist is None else allowlist

    def complete[OutputT: BaseModel](
        self, agent: AgentSpec[OutputT], data: Sequence[UntrustedData]
    ) -> OutputT:
        """Run an agent on untrusted data and return its checked output."""
        check_tools(agent.name, agent.tools, self._allowlist)
        request = build_request(agent, data, self._model)
        started = time.perf_counter()
        reply: LlmReply | None = None
        cost = Decimal(0)
        output: JsonValue = None
        failure: LlmError | None = None
        try:
            if self._backend.costs_money:
                price = price_of(request.model)
                maximum = price.cost(self._backend.max_input_tokens(request), request.max_tokens)
                with self._budget.reserve(maximum) as reservation:
                    cost = maximum  # Until we know better: the call may be billed and then fail.
                    try:
                        reply = self._backend.send(request)
                    except ApiCallError as error:
                        if not error.may_be_billed:
                            cost = Decimal(0)
                            reservation.settle(cost)
                        raise
                    cost = price.cost(reply.input_tokens, reply.output_tokens)
                    reservation.settle(cost)
            else:
                reply = self._backend.send(request)
            result = _parse(agent.output_model, reply)
            output = redact(result.model_dump(mode="json"))
        except LlmError as error:
            failure = error
            raise
        finally:
            self._trace.record(
                StepRecord(
                    name=agent.name,
                    status="succeeded" if output is not None else "failed",
                    model=request.model,
                    prompt=agent.prompt.name,
                    prompt_hash=agent.prompt.hash,
                    input_refs=[item.reference for item in data],
                    input_hash=hashlib.sha256(request.user.encode()).hexdigest(),
                    input_tokens=reply.input_tokens if reply else 0,
                    output_tokens=reply.output_tokens if reply else 0,
                    cost_usd=cost,
                    duration_ms=round((time.perf_counter() - started) * 1000),
                    output=output,
                    error=f"{type(failure).__name__}: {failure}" if failure else None,
                )
            )
        return result


def build_request[OutputT: BaseModel](
    agent: AgentSpec[OutputT], data: Sequence[UntrustedData], model: str
) -> LlmRequest:
    """Combine our own instructions with the marked untrusted data."""
    return LlmRequest(
        model=model,
        system=f"{agent.prompt.text}\n\n{UNTRUSTED_NOTICE}",
        user="\n\n".join(item.render() for item in data),
        output_schema=transform_schema(agent.output_model),
        max_tokens=agent.max_tokens,
        effort=agent.effort,
    )


def _parse[OutputT: BaseModel](output_model: type[OutputT], reply: LlmReply) -> OutputT:
    if reply.stop_reason == "refusal":
        raise RefusalError(reply.refusal_category)
    if reply.stop_reason != "end_turn":
        raise TruncatedOutputError(f"the answer is incomplete (stop reason: {reply.stop_reason})")
    try:
        return output_model.model_validate_json(reply.text)
    except ValidationError as error:
        problems = [
            f"{'.'.join(map(str, item['loc'])) or 'answer'}: {item['type']}"
            for item in error.errors(include_input=False, include_url=False)
        ]
        raise InvalidOutputError("; ".join(problems)) from None
