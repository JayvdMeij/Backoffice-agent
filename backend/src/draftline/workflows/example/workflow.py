"""From maintenance note to approved work order."""

from collections.abc import Iterable, Mapping

from draftline.core.context import ActionContext, RunContext
from draftline.core.drafts import ActionResult, ApprovedDraft, DraftView, Fact, SourceText
from draftline.core.evals.cases import (
    CaseInput,
    CorrectionField,
    EvalCase,
    Expected,
    RightAnswer,
)
from draftline.core.evals.scoring import Score
from draftline.core.llm.prompts import AgentSpec, load_prompt
from draftline.core.llm.untrusted import UntrustedData
from draftline.core.redaction import redact_text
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
    correction_fields = [  # noqa: RUF012
        CorrectionField(
            name="urgency",
            label="Right urgency",
            options={"low": "Low", "normal": "Normal", "high": "High"},
        ),
        CorrectionField(
            name="missing",
            label="What the note does not say",
            options={"site": "The site", "pump_id": "The pump"},
            multiple=True,
        ),
    ]

    def fetch_inputs(self, ctx: RunContext) -> Iterable[MaintenanceNote]:
        """The example has no source of its own; pass a note with ``--input``."""
        return []

    def run(self, item: MaintenanceNote, ctx: RunContext) -> WorkOrder:
        """Ask one agent for a work order."""
        return ctx.llm.complete(TRIAGE, [UntrustedData(item.reference, item.text)])

    def sources(self, item: MaintenanceNote) -> list[SourceText]:
        """The note is the only source."""
        return [SourceText(id=item.reference, text=item.text)]

    def to_view(self, draft: WorkOrder) -> DraftView:
        """Show the work order to a reviewer."""
        facts = {"Site": draft.site, "Pump": draft.pump_id}
        pump = f"pump {draft.pump_id}" if draft.pump_id else "an unknown pump"
        return DraftView(
            title=f"Work order for {pump}",
            summary=draft.summary,
            outcome=f"{draft.urgency} urgency",
            facts=[Fact(label=label, value=text) for label, text in facts.items() if text],
            missing=[*draft.missing],
            on_approval="Saves the work order as a file.",
        )

    def execute(self, approved: ApprovedDraft[WorkOrder], ctx: ActionContext) -> ActionResult:
        """Write the approved work order to the outbox."""
        ctx.outbox.mkdir(parents=True, exist_ok=True)
        path = ctx.outbox / f"work-order-{approved.draft_id}.json"
        path.write_text(approved.draft.model_dump_json(indent=2), encoding="utf-8")
        return ActionResult(summary="Work order written", reference=path.name)

    def right_answer(self, correction: Mapping[str, list[str]]) -> RightAnswer:
        """Missing facts must be empty and reported."""
        missing = correction["missing"]
        return RightAnswer(
            category="missing_info" if missing else "relevant",
            expected=Expected(
                fields={"urgency": correction["urgency"][0]},
                must_be_null=missing,
                must_flag_missing=missing,
            ),
        )

    def case_input(self, item: MaintenanceNote) -> CaseInput:
        """A note is small enough to put in the case itself."""
        return CaseInput(
            input={"reference": item.reference, "text": redact_text(item.text)},
            group=item.reference,
            origin="synthetic",
        )

    def score(self, case: EvalCase, draft: WorkOrder) -> list[Score]:
        """Null fields and the list of missing fields must agree."""
        empty = {name for name in ("site", "pump_id") if getattr(draft, name) is None}
        consistent = set(draft.missing) <= empty
        return [Score(check="missing_is_consistent", passed=consistent, actual=[*draft.missing])]
