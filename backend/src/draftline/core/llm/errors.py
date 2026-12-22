"""Everything that can go wrong with a model call, as separate types.

Messages never contain model output or source text, because they end up in traces.
"""


class LlmError(Exception):
    """Base class for all errors of the LLM client."""


class RefusalError(LlmError):
    """The model declined the request."""

    def __init__(self, category: str | None) -> None:
        super().__init__(f"the model declined the request (category: {category or 'none given'})")
        self.category = category


class TruncatedOutputError(LlmError):
    """The answer stopped before it was complete."""


class InvalidOutputError(LlmError):
    """The answer does not fit the output model."""


class BudgetExceededError(LlmError):
    """The call could cost more than what is left of the budget."""


class RecordingNotFoundError(LlmError):
    """Mock mode has no recorded answer for this exact request."""


class UnknownModelError(LlmError):
    """The model has no price in models.yaml, so its cost cannot be limited."""


class ApiCallError(LlmError):
    """The API returned an error or did not answer."""

    def __init__(self, message: str, *, may_be_billed: bool) -> None:
        super().__init__(message)
        self.may_be_billed = may_be_billed


class AccountError(ApiCallError):
    """Every call will fail until a person fixes the account or the settings."""

    def __init__(self, message: str) -> None:
        super().__init__(message, may_be_billed=False)
