"""Run a workflow on its eval cases."""

from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor

from draftline.core.context import RunContext
from draftline.core.drafts import draft_payload
from draftline.core.evals.cases import EvalCase
from draftline.core.evals.report import CaseResult, EvalMeta, EvalReport
from draftline.core.evals.scoring import Score, standard_scores
from draftline.core.llm.budget import Budget
from draftline.core.llm.client import LlmClient
from draftline.core.llm.request import Backend
from draftline.core.redaction import redact, redact_text
from draftline.core.trace import MemoryTrace
from draftline.core.workflow import AnyWorkflow


def run_eval(
    workflow: AnyWorkflow,
    cases: Sequence[EvalCase],
    backend: Backend,
    budget: Budget,
    meta: EvalMeta,
    *,
    workers: int = 4,
) -> EvalReport:
    """Run every case and score it. All cases share one budget."""

    def run_case(case: EvalCase) -> tuple[CaseResult, MemoryTrace]:
        trace = MemoryTrace()
        llm = LlmClient(backend, meta.model, budget, trace)
        scores: list[Score] = []
        error = None
        try:
            item = workflow.input_model.model_validate(case.input)
            draft = workflow.run(item, RunContext(as_of=case.as_of, llm=llm))
            view = workflow.to_view(draft)
            scores = standard_scores(case, draft_payload(draft), view)
            scores += workflow.score(case, draft)
        except Exception as caught:
            scores = []
            error = f"{type(caught).__name__}: {redact_text(str(caught))}"
        safe = [s.model_copy(update={"actual": redact(s.actual)}) for s in scores]
        result = CaseResult(
            id=case.id,
            category=case.category,
            split=case.split,
            as_of=case.as_of,
            scores=safe,
            error=error,
        )
        return result, trace

    with ThreadPoolExecutor(workers) as pool:
        results = list(pool.map(run_case, cases))
    steps = [step for _, trace in results for step in trace.steps]
    return EvalReport(
        meta=meta,
        prompts={step.prompt: step.prompt_hash for step in steps},
        cost_usd=budget.spent,
        cases=[result for result, _ in results],
    )
