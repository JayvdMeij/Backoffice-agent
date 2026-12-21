"""Versioned prompts, and the agents that use them."""

import hashlib
import re
from dataclasses import dataclass
from importlib.resources import files
from typing import Literal

from pydantic import BaseModel

Effort = Literal["low", "medium", "high", "xhigh", "max"]

_FILE_NAME = re.compile(r"^[a-z0-9_]+\.v\d+$")


@dataclass(frozen=True, slots=True)
class Prompt:
    """A prompt file. The hash also shows a change without a new version number."""

    name: str
    text: str

    @property
    def hash(self) -> str:
        """Short hash of the text."""
        return hashlib.sha256(self.text.encode()).hexdigest()[:12]


def load_prompt(package: str, name: str) -> Prompt:
    """Load ``prompts/<name>.md`` from a workflow package, for example ``triage.v1``."""
    if not _FILE_NAME.match(name):
        raise ValueError(f"prompt name must look like 'triage.v1', got {name!r}")
    text = files(package).joinpath("prompts", f"{name}.md").read_text(encoding="utf-8")
    return Prompt(name=name, text=text.strip())


@dataclass(frozen=True, slots=True)
class AgentSpec[OutputT: BaseModel]:
    """One model call with a fixed job.

    ``tools`` must be on the allowlist, see ``tools.py``. A request cannot send tools to a
    model yet, because no agent needs one.
    """

    name: str
    prompt: Prompt
    output_model: type[OutputT]
    max_tokens: int
    effort: Effort
    tools: tuple[str, ...] = ()
