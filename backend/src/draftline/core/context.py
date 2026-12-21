"""What a workflow gets to work with."""

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from draftline.core.llm.client import LlmClient


@dataclass(frozen=True, slots=True)
class RunContext:
    """For preparing a draft. It offers no way to act on the outside world."""

    as_of: date
    """The only source of "today"."""
    llm: LlmClient


@dataclass(frozen=True, slots=True)
class ActionContext:
    """For executing an approved draft."""

    as_of: date
    outbox: Path
    """Folder for actions that write a file."""
