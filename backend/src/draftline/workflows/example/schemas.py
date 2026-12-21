"""Input and output of the example workflow."""

from typing import Literal

from pydantic import Field

from draftline.core.models import StrictModel


class MaintenanceNote(StrictModel):
    """A note someone wrote about a pump."""

    reference: str
    text: str = Field(min_length=1)


class WorkOrder(StrictModel):
    """The draft. Unknown facts are null and listed in ``missing``."""

    summary: str
    urgency: Literal["low", "normal", "high"]
    site: str | None
    pump_id: str | None
    missing: list[Literal["site", "pump_id"]]
