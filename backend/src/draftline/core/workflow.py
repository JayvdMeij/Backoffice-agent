"""The interface every workflow implements, and how workflows are found."""

import importlib
import pkgutil
from collections.abc import Iterable, Mapping
from types import ModuleType
from typing import Any, Protocol, runtime_checkable

from pydantic import BaseModel

import draftline.workflows
from draftline.core.context import ActionContext, RunContext
from draftline.core.drafts import ActionResult, ApprovedDraft, DraftView, SourceText
from draftline.core.evals.cases import CaseInput, CorrectionField, EvalCase, RightAnswer
from draftline.core.evals.scoring import Score


class Workflow[InputT: BaseModel, DraftT: BaseModel](Protocol):
    """One kind of recurring work, from input to approved action."""

    @property
    def name(self) -> str:
        """Must equal the folder name."""

    @property
    def version(self) -> str: ...

    @property
    def input_model(self) -> type[InputT]: ...

    @property
    def draft_model(self) -> type[DraftT]: ...

    def fetch_inputs(self, ctx: RunContext) -> Iterable[InputT]:
        """Return new work to prepare."""

    def run(self, item: InputT, ctx: RunContext) -> DraftT:
        """Prepare a draft. Must not change anything outside the system."""

    def sources(self, item: InputT) -> list[SourceText]:
        """Return the text the draft is based on. Quotes point to these ids."""

    def to_view(self, draft: DraftT) -> DraftView:
        """Describe the draft for a reviewer."""

    def execute(self, approved: ApprovedDraft[DraftT], ctx: ActionContext) -> ActionResult:
        """Carry out an approved draft. Called at most once per draft."""

    @property
    def correction_fields(self) -> list[CorrectionField]:
        """What to ask a reviewer who makes an eval case from a rejection."""

    def right_answer(self, correction: Mapping[str, list[str]]) -> RightAnswer:
        """Turn the answers into an expectation. Raise a ValueError when they do not fit."""

    def case_input(self, item: InputT) -> CaseInput:
        """Make the input fit for the repository: no live source and no contact details."""

    def score(self, case: EvalCase, draft: DraftT) -> list[Score]:
        """Return checks on top of the standard ones. An empty list is fine."""


@runtime_checkable
class FollowsUp(Protocol):
    """Optional, for a workflow whose result lives on in another system."""

    @property
    def name(self) -> str: ...

    def follow_up(self, result: ActionResult) -> str | None:
        """Return the state of a result now, in a few words. None when there is none."""


@runtime_checkable
class Editable[DraftT: BaseModel](Protocol):
    """Optional, for a workflow with a text that a reviewer may change before approving.

    ``to_view`` shows that text in ``editable``.
    """

    def with_text(self, draft: DraftT, text: str) -> DraftT:
        """Return the draft with the text of the reviewer."""


# Any: the registry holds workflows with different input and draft types.
AnyWorkflow = Workflow[Any, Any]


class UnknownWorkflowError(LookupError):
    """There is no workflow with this name."""


def discover_workflows(package: ModuleType = draftline.workflows) -> dict[str, AnyWorkflow]:
    """Import every folder in the package and collect its ``workflow`` object."""
    found: dict[str, AnyWorkflow] = {}
    for module_info in pkgutil.iter_modules(package.__path__):
        module = importlib.import_module(f"{package.__name__}.{module_info.name}")
        workflow: AnyWorkflow | None = getattr(module, "workflow", None)
        if workflow is None:
            raise TypeError(f"{module.__name__} must define `workflow`")
        if workflow.name != module_info.name:
            raise ValueError(f"workflow {workflow.name!r} is in folder {module_info.name!r}")
        found[workflow.name] = workflow
    return found


def get_workflow(name: str) -> AnyWorkflow:
    """Return one workflow by name."""
    workflows = discover_workflows()
    if name not in workflows:
        raise UnknownWorkflowError(f"unknown workflow {name!r}; available: {sorted(workflows)}")
    return workflows[name]
