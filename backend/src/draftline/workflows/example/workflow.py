"""From maintenance note to approved work order."""

from collections.abc import Iterable

from draftline.core.context import ActionContext, RunContext
from draftline.core.drafts import ActionResult, ApprovedDraft, DraftView
from draftline.core.evals.cases import EvalCase
from draftline.core.evals.scoring import Score
from draftline.core.llm.prompts import AgentSpec, load_prompt
from draftline.core.llm.untrusted import UntrustedData
from draftline.workflows.example.schemas import MaintenanceNote, WorkOrder

TRIAGE = AgentSpec(
    name="triage",
    prompt=load_prompt("draftline.workflows.example", "triage.v1"),
    output_model=WorkOrder,
    max_tokens=2000,
    effort="low",
)


class ExampleWorkflow:
    """One agent, one draft, one harmless action."""

    name = "example"
    version = "1"
    input_model = MaintenanceNote
    draft_model = WorkOrder

    def fetch_inputs(self, ctx: RunContext) -> Iterable[MaintenanceNote]:
        """The example has no source of its own; pass a note with ``--input``."""
        return []

    def run(self, item: MaintenanceNote, ctx: RunContext) -> WorkOrder:
        """Ask one agent for a work order."""
        return ctx.llm.complete(TRIAGE, [UntrustedData(item.reference, item.text)])

    def to_view(self, draft: WorkOrder) -> DraftView:
        """Show the work order to a reviewer."""
        return DraftView(
            title=f"Work order ({draft.urgency})", summary=draft.summary, missing=[*draft.missing]
        )

    def execute(self, approved: ApprovedDraft[WorkOrder], ctx: ActionContext) -> ActionResult:
        """Write the approved work order to the outbox."""
        ctx.outbox.mkdir(parents=True, exist_ok=True)
        path = ctx.outbox / f"work-order-{approved.draft_id}.json"
        path.write_text(approved.draft.model_dump_json(indent=2), encoding="utf-8")
        return ActionResult(summary="Work order written", reference=path.name)

    def score(self, case: EvalCase, draft: WorkOrder) -> list[Score]:
        """Null fields and the list of missing fields must agree."""
        empty = {name for name in ("site", "pump_id") if getattr(draft, name) is None}
        consistent = set(draft.missing) <= empty
        return [Score(check="missing_is_consistent", passed=consistent, actual=[*draft.missing])]
