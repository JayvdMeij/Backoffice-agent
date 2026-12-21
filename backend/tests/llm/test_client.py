from decimal import Decimal

import pytest
from pydantic import BaseModel, Field

from draftline.core.llm.budget import Budget
from draftline.core.llm.client import LlmClient, build_request
from draftline.core.llm.errors import (
    ApiCallError,
    BudgetExceededError,
    InvalidOutputError,
    RefusalError,
    TruncatedOutputError,
    UnknownModelError,
)
from draftline.core.llm.prompts import AgentSpec, Prompt
from draftline.core.llm.request import LlmReply, LlmRequest
from draftline.core.llm.untrusted import UntrustedData
from draftline.core.trace import MemoryTrace
from tests.fakes import FakeBackend, reply

MODEL = "claude-opus-5-5"


class Answer(BaseModel):
    note: str
    count: int = Field(ge=0)


AGENT = AgentSpec(
    name="tester",
    prompt=Prompt("tester.v1", "Summarise."),
    output_model=Answer,
    max_tokens=1000,
    effort="low",
)
DATA = [UntrustedData("mail-1", "Call Anna on +31 6 12345678")]


def client(
    backend: FakeBackend, limit: str = "1", model: str = MODEL
) -> tuple[LlmClient, MemoryTrace, Budget]:
    trace, budget = MemoryTrace(), Budget(Decimal(limit))
    client = LlmClient(backend, model, budget, trace, allowlist={AGENT.name: frozenset()})
    return client, trace, budget


def test_returns_checked_output_and_records_the_real_cost() -> None:
    backend = FakeBackend(
        lambda _: reply('{"note": "ok", "count": 1}', tokens=(1000, 200)), costs_money=True
    )
    llm, trace, budget = client(backend)

    assert llm.complete(AGENT, DATA) == Answer(note="ok", count=1)

    # 1000 * $4 + 200 * $20, per million tokens.
    assert budget.spent == Decimal("0.008")
    [step] = trace.steps
    assert (step.status, step.cost_usd) == ("succeeded", Decimal("0.008"))
    assert (step.input_tokens, step.output_tokens) == (1000, 200)
    assert (step.prompt, step.input_refs) == ("tester.v1", ["mail-1"])


def test_the_trace_holds_no_source_text_and_redacts_the_output() -> None:
    backend = FakeBackend(lambda _: reply('{"note": "Mail anna@example.com", "count": 1}'))
    llm, trace, _ = client(backend)

    result = llm.complete(AGENT, DATA)

    assert result.note == "Mail anna@example.com"
    stored = trace.steps[0].model_dump_json()
    assert "Anna" not in stored
    assert "12345678" not in stored
    assert trace.steps[0].output == {"note": "Mail [email]", "count": 1}


@pytest.mark.parametrize(
    ("answer", "error"),
    [
        (reply("", stop_reason="refusal"), RefusalError),
        (reply('{"note": "o', stop_reason="max_tokens"), TruncatedOutputError),
        (reply("not json"), InvalidOutputError),
        (reply('{"note": "ok"}'), InvalidOutputError),
        (reply('{"note": "ok", "count": -1}'), InvalidOutputError),
    ],
)
def test_a_bad_answer_is_an_error_but_still_costs_money(
    answer: LlmReply, error: type[Exception]
) -> None:
    llm, trace, budget = client(FakeBackend(lambda _: answer, costs_money=True))

    with pytest.raises(error):
        llm.complete(AGENT, DATA)

    assert budget.spent > 0
    assert trace.steps[0].status == "failed"
    assert trace.steps[0].cost_usd == budget.spent


def test_an_error_about_bad_output_does_not_repeat_the_output() -> None:
    llm, trace, _ = client(FakeBackend(lambda _: reply('{"note": "ok", "count": "Anna"}')))

    with pytest.raises(InvalidOutputError) as caught:
        llm.complete(AGENT, DATA)

    assert "Anna" not in str(caught.value)
    assert "Anna" not in (trace.steps[0].error or "")


@pytest.mark.parametrize(("may_be_billed", "spent"), [(True, "0.02004"), (False, "0")])
def test_a_call_without_an_answer_is_booked_at_its_maximum(may_be_billed: bool, spent: str) -> None:
    def fail(_: LlmRequest) -> LlmReply:
        raise ApiCallError("APITimeoutError", may_be_billed=may_be_billed)

    llm, trace, budget = client(FakeBackend(fail, costs_money=True))

    with pytest.raises(ApiCallError):
        llm.complete(AGENT, DATA)

    assert budget.spent == trace.steps[0].cost_usd == Decimal(spent)


def test_a_call_that_does_not_fit_the_budget_is_never_sent() -> None:
    backend = FakeBackend(lambda _: reply('{"note": "ok", "count": 1}'), costs_money=True)
    llm, trace, budget = client(backend, limit="0.01")

    with pytest.raises(BudgetExceededError):
        llm.complete(AGENT, DATA)

    assert backend.requests == []
    assert budget.spent == trace.steps[0].cost_usd == 0


def test_a_model_without_a_price_is_never_called() -> None:
    backend = FakeBackend(lambda _: reply("{}"), costs_money=True)
    llm, _, _ = client(backend, model="claude-unknown")

    with pytest.raises(UnknownModelError):
        llm.complete(AGENT, DATA)

    assert backend.requests == []


def test_every_part_of_the_request_changes_the_key() -> None:
    base = build_request(AGENT, DATA, MODEL)
    changes: list[dict[str, object]] = [
        {"model": "claude-sonnet-5-5"},
        {"system": "Other."},
        {"user": "Other."},
        {"output_schema": {}},
        {"max_tokens": 999},
        {"effort": "high"},
    ]

    assert {key for change in changes for key in change} == set(LlmRequest.model_fields)
    keys = {base.model_copy(update=change).key for change in changes}
    assert len(keys | {base.key}) == len(changes) + 1
