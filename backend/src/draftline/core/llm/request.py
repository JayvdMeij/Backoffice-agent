"""One request to a model and its reply, independent of who answers it."""

import hashlib
import json
from typing import Protocol

from pydantic import JsonValue

from draftline.core.llm.prompts import Effort
from draftline.core.models import StrictModel


class LlmRequest(StrictModel):
    """Everything that influences the answer."""

    model: str
    system: str
    user: str
    output_schema: dict[str, JsonValue]
    max_tokens: int
    effort: Effort

    @property
    def key(self) -> str:
        """Hash of the whole request. Mock mode finds a recording by this key."""
        canonical = json.dumps(self.model_dump(mode="json"), sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(canonical.encode()).hexdigest()


class LlmReply(StrictModel):
    """The raw answer, before it is checked."""

    text: str
    stop_reason: str
    refusal_category: str | None = None
    input_tokens: int
    output_tokens: int


class Backend(Protocol):
    """Answers requests: the live API, or recordings."""

    @property
    def costs_money(self) -> bool: ...

    def max_input_tokens(self, request: LlmRequest) -> int:
        """Return a safe upper estimate of the input tokens."""

    def send(self, request: LlmRequest) -> LlmReply: ...
