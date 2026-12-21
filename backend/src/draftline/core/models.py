"""Base class for data that must match its definition exactly."""

from pydantic import BaseModel, ConfigDict


class StrictModel(BaseModel):
    """Immutable, and unknown fields are errors: a typo must not be ignored silently."""

    model_config = ConfigDict(extra="forbid", frozen=True)
