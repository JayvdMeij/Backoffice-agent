"""What a model call costs."""

from decimal import Decimal
from functools import lru_cache
from importlib.resources import files

import yaml
from pydantic import TypeAdapter

from draftline.core.llm.errors import UnknownModelError
from draftline.core.models import StrictModel

_MILLION = Decimal(1_000_000)


class ModelPrice(StrictModel):
    """Price in USD per million tokens."""

    input: Decimal
    output: Decimal

    def cost(self, input_tokens: int, output_tokens: int) -> Decimal:
        """Return the cost of a call in USD."""
        return (input_tokens * self.input + output_tokens * self.output) / _MILLION


@lru_cache
def _prices() -> dict[str, ModelPrice]:
    text = files("draftline.core.llm").joinpath("models.yaml").read_text(encoding="utf-8")
    return TypeAdapter(dict[str, ModelPrice]).validate_python(yaml.safe_load(text))


def price_of(model: str) -> ModelPrice:
    """Return the price of a model, or fail when we do not know it."""
    try:
        return _prices()[model]
    except KeyError:
        raise UnknownModelError(f"no price for {model!r} in models.yaml") from None
