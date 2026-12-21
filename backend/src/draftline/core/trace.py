"""What we remember of every step of a run."""

from decimal import Decimal
from typing import Literal, Protocol

from pydantic import JsonValue

from draftline.core.models import StrictModel


class StepRecord(StrictModel):
    """One step. It holds no source text, only references and a hash."""

    name: str
    status: Literal["succeeded", "failed"]
    model: str
    prompt: str
    prompt_hash: str
    input_refs: list[str]
    input_hash: str
    input_tokens: int
    output_tokens: int
    cost_usd: Decimal
    duration_ms: int
    output: JsonValue = None
    """Already redacted."""
    error: str | None = None


class Trace(Protocol):
    """Somewhere to store steps."""

    def record(self, step: StepRecord) -> None: ...


class MemoryTrace:
    """Keeps the steps in memory. Used by evals and tests."""

    def __init__(self) -> None:
        self.steps: list[StepRecord] = []

    def record(self, step: StepRecord) -> None:
        """Remember a step."""
        self.steps.append(step)

    @property
    def cost_usd(self) -> Decimal:
        """Total cost of all steps."""
        return sum((step.cost_usd for step in self.steps), Decimal(0))
