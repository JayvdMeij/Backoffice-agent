from dataclasses import replace
from decimal import Decimal

import pytest

from draftline.core.llm.budget import Budget
from draftline.core.llm.client import LlmClient
from draftline.core.llm.tools import ToolNotAllowedError, check_tools, tool_allowlist
from draftline.core.llm.untrusted import UntrustedData
from draftline.core.trace import MemoryTrace
from draftline.workflows.example.workflow import TRIAGE
from draftline.workflows.inbound.workflow import read_mail_agent
from draftline.workflows.leads.workflow import qualify_agent
from draftline.workflows.tenders.workflow import assess_agent
from tests.fakes import FakeBackend, reply
from tests.tenders.build import PROFILE

AGENTS = [TRIAGE, assess_agent(PROFILE), qualify_agent(PROFILE), read_mail_agent(PROFILE, [])]


def test_the_list_is_exactly_our_agents_and_none_has_a_tool() -> None:
    """A new tool must change this test, so it cannot slip in."""
    assert tool_allowlist() == {agent.name: frozenset() for agent in AGENTS}
    assert all(agent.tools == () for agent in AGENTS)


@pytest.mark.parametrize("changes", [{"tools": ("send_email",)}, {"name": "unknown"}])
def test_a_forbidden_agent_or_tool_never_reaches_the_model(changes: dict[str, object]) -> None:
    backend = FakeBackend(lambda _: reply("{}"))
    client = LlmClient(backend, "m", Budget(Decimal(0)), MemoryTrace())
    agent = replace(TRIAGE, **changes)  # type: ignore[arg-type]

    with pytest.raises(ToolNotAllowedError):
        client.complete(agent, [UntrustedData("x", "text")])

    assert backend.requests == []


def test_only_the_tools_of_the_agent_itself_are_allowed() -> None:
    allowlist = {"a": frozenset({"search"}), "b": frozenset[str]()}

    check_tools("a", ["search"], allowlist)
    with pytest.raises(ToolNotAllowedError, match="search"):
        check_tools("b", ["search"], allowlist)
