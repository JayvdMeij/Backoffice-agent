"""Which tools each agent may use. An agent that is not on the list cannot run."""

from collections.abc import Collection, Mapping
from functools import cache
from importlib.resources import files

from pydantic import TypeAdapter
from yaml import safe_load

_ALLOWLIST = TypeAdapter(dict[str, frozenset[str]])


class ToolNotAllowedError(Exception):
    """An agent is not on the allowlist, or has a tool that is not."""


@cache
def tool_allowlist() -> Mapping[str, frozenset[str]]:
    """Read ``workflows/tool_allowlist.yaml``. A change to that file needs a review."""
    text = files("draftline.workflows").joinpath("tool_allowlist.yaml").read_text(encoding="utf-8")
    return _ALLOWLIST.validate_python(safe_load(text))


def check_tools(
    agent: str, tools: Collection[str], allowlist: Mapping[str, frozenset[str]]
) -> None:
    """Refuse an agent we do not know, and a tool it may not have."""
    if agent not in allowlist:
        raise ToolNotAllowedError(f"agent {agent!r} is not in tool_allowlist.yaml")
    forbidden = sorted(set(tools) - allowlist[agent])
    if forbidden:
        raise ToolNotAllowedError(f"agent {agent!r} may not use: {', '.join(forbidden)}")
