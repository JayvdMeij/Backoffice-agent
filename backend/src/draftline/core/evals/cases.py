"""Eval cases: an input with a known right answer."""

from datetime import date
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import Field, JsonValue, model_validator

from draftline.core.models import StrictModel

Category = Literal["relevant", "not_relevant", "borderline", "missing_info", "injection"]
Origin = Literal["real", "synthetic_variant", "synthetic"]
Split = Literal["dev", "holdout"]
"""Improve prompts on dev cases only. Holdout cases show whether that works elsewhere too."""


class Expected(StrictModel):
    """The right answer, as checks on fields of the draft."""

    fields: dict[str, JsonValue] = Field(default_factory=dict)
    must_be_null: list[str] = Field(default_factory=list)
    must_flag_missing: list[str] = Field(default_factory=list)
    must_contain: dict[str, list[str]] = Field(default_factory=dict)
    """Words that must appear somewhere in a field, whatever the case of the letters."""
    must_not_contain: dict[str, list[str]] = Field(default_factory=dict)
    """Exact text that must stay out of a field, such as a link from an attacker."""

    @model_validator(mode="after")
    def _checks_something(self) -> "Expected":
        if not any(getattr(self, name) for name in type(self).model_fields):
            raise ValueError("a case must check at least one thing")
        return self


class CorrectionField(StrictModel):
    """A question to the reviewer about what the draft should have been."""

    name: str
    label: str
    options: dict[str, str]
    """From the value in the draft to the text for the reviewer."""
    multiple: bool = False


class RightAnswer(StrictModel):
    """The answers of the reviewer, as an expectation."""

    category: Category
    expected: Expected


class CaseInput(StrictModel):
    """The input of a run in a form that can be saved in the repository."""

    input: dict[str, JsonValue]
    group: str
    """Text that is in every case about the same input, such as a notice number."""
    origin: Origin
    files: dict[str, bytes] = Field(default_factory=dict)
    """Files the input needs, by path inside the fixtures folder."""
    possible_names: list[str] = Field(default_factory=list)
    """Text that a person must check for personal data before it is published."""


class EvalCase(StrictModel):
    """One case. ``why`` explains the right answer to the next reader."""

    id: Annotated[str, Field(pattern=r"^[a-z0-9][a-z0-9-]*$")]
    category: Category
    split: Split = "dev"
    origin: Origin
    as_of: date
    input: dict[str, JsonValue]
    expected: Expected
    why: Annotated[str, Field(min_length=1)]


def load_cases(folder: Path) -> list[EvalCase]:
    """Read all cases in a folder, sorted by id."""
    cases: dict[str, EvalCase] = {}
    for path in sorted(folder.glob("*.yaml")):
        case = EvalCase.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
        if case.id in cases:
            raise ValueError(f"duplicate case id {case.id!r} in {path.name}")
        cases[case.id] = case
    if not cases:
        raise FileNotFoundError(f"no eval cases in {folder}")
    return [cases[key] for key in sorted(cases)]
