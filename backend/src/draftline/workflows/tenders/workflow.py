"""From notice to go/no-go proposal."""

import logging
from collections.abc import Iterable, Iterator
from datetime import timedelta

import yaml

from draftline.core.company_profile import CompanyProfile, load_company_profile
from draftline.core.config import Settings, get_settings
from draftline.core.context import ActionContext, RunContext
from draftline.core.drafts import ActionResult, ApprovedDraft, DraftView
from draftline.core.evals.cases import EvalCase
from draftline.core.evals.scoring import Score
from draftline.core.llm.prompts import AgentSpec, Prompt, load_prompt
from draftline.core.llm.untrusted import UntrustedData
from draftline.workflows.tenders import rules
from draftline.workflows.tenders.notice import Lot, Notice, parse_notice
from draftline.workflows.tenders.schemas import (
    Assessment,
    LotResult,
    SourceRef,
    TenderDraft,
    TenderInput,
)
from draftline.workflows.tenders.ted_client import TedClient

logger = logging.getLogger(__name__)

SEARCH_DAYS = 30
_TED_COUNTRY = {"NL": "NLD", "BE": "BEL", "DE": "DEU"}


def assess_agent(profile: CompanyProfile) -> AgentSpec[Assessment]:
    """Combine the prompt with the company profile. Both count for the prompt hash."""
    prompt = load_prompt("draftline.workflows.tenders", "assess.v1")
    hard = profile.decision_rules.hard
    company = yaml.safe_dump(
        {
            "name": profile.name,
            "summary": profile.summary,
            "products": profile.products,
            "services": profile.services,
            "never_does": hard.excluded_work.items,
            "certificates_held": [
                {"name": held.name, "also_covers": held.covers} for held in hard.credentials.held
            ],
        },
        sort_keys=False,
        allow_unicode=True,
    )
    return AgentSpec(
        name="assess",
        prompt=Prompt(name=prompt.name, text=f"{prompt.text}\n\n# The company\n\n{company}"),
        output_model=Assessment,
        max_tokens=12_000,
        effort="medium",
    )


class TenderWorkflow:
    """Code checks the fields, one agent reads the text, code decides."""

    name = "tenders"
    version = "1"
    input_model = TenderInput
    draft_model = TenderDraft

    def fetch_inputs(self, ctx: RunContext) -> Iterator[TenderInput]:
        """Find recent notices and skip those that cannot fit."""
        settings = get_settings()
        profile = _profile(settings)
        hard = profile.decision_rules.hard
        ted = TedClient(settings.cache_dir)
        numbers = ted.search(
            cpv=[prefix.ljust(8, "0") for prefix in hard.core_work.cpv_prefixes],
            countries=[_TED_COUNTRY[code] for code in hard.countries.allowed],
            since=ctx.as_of - timedelta(days=SEARCH_DAYS),
            until=ctx.as_of,
        )
        logger.info("TED has %d tenders from the last %d days", len(numbers), SEARCH_DAYS)
        for number in numbers:
            notice = parse_notice(ted.notice_xml(number))
            reasons = _certain_rejections(notice, profile, ctx)
            if reasons:
                logger.info("Skipped %s: %s", number, " ".join(reasons))
            else:
                yield TenderInput(notice=number)

    def run(self, item: TenderInput, ctx: RunContext) -> TenderDraft:
        """Prepare a proposal for one notice."""
        settings = get_settings()
        profile = _profile(settings)
        notice = _load(item, settings)
        fields = {
            lot.id: rules.check_fields(notice, lot, profile, ctx.as_of) for lot in notice.lots
        }
        if all(rules.certain_rejection(findings) for findings in fields.values()):
            return _draft(
                notice,
                profile,
                ctx,
                None,
                [
                    LotResult(
                        lot_id=lot.id, title=lot.title, decision="no_go", findings=fields[lot.id]
                    )
                    for lot in notice.lots
                ],
            )

        assessment = ctx.llm.complete(assess_agent(profile), _data(notice))
        by_lot = {lot.lot_id: lot for lot in assessment.lots}
        lots = []
        for lot in notice.lots:
            findings = rules.combine(fields[lot.id], by_lot.get(lot.id), assessment.contradictions)
            lots.append(
                LotResult(
                    lot_id=lot.id,
                    title=lot.title,
                    decision=rules.decide(findings, profile),
                    findings=findings,
                )
            )
        return _draft(notice, profile, ctx, assessment, lots)

    def to_view(self, draft: TenderDraft) -> DraftView:
        """Show the proposal to a reviewer."""
        return DraftView(
            title=f"{draft.decision}: {draft.title}",
            summary=draft.summary,
            missing=[*draft.missing],
        )

    def execute(self, approved: ApprovedDraft[TenderDraft], ctx: ActionContext) -> ActionResult:
        """Record the approved decision. Nothing is sent to the buyer."""
        ctx.outbox.mkdir(parents=True, exist_ok=True)
        path = ctx.outbox / f"tender-{approved.draft.notice}-{approved.draft_id}.json"
        path.write_text(approved.draft.model_dump_json(indent=2), encoding="utf-8")
        return ActionResult(
            summary=f"Recorded {approved.draft.decision} for {approved.draft.notice}",
            reference=path.name,
        )

    def score(self, case: EvalCase, draft: TenderDraft) -> list[Score]:
        """Check that every quote is really in the segment it points to."""
        notice = _load(TenderInput.model_validate(case.input), get_settings())
        sources = list(_sources(draft))
        if not sources:
            return []
        wrong = [ref.model_dump(mode="json") for ref in sources if not _is_literal(ref, notice)]
        return [Score(check="quotes_are_literal", passed=not wrong, actual=[*wrong])]


def _profile(settings: Settings) -> CompanyProfile:
    return load_company_profile(settings.fixtures_dir / "company_profile.yaml")


def _load(item: TenderInput, settings: Settings) -> Notice:
    if item.fixture:
        return parse_notice((settings.fixtures_dir / "ted" / item.fixture).read_bytes())
    if item.notice is None:
        raise ValueError("the input has no notice")
    return parse_notice(TedClient(settings.cache_dir).notice_xml(item.notice))


def _certain_rejections(notice: Notice, profile: CompanyProfile, ctx: RunContext) -> list[str]:
    """Return the reasons when code rejects every lot, and nothing otherwise."""
    reasons: dict[str, None] = {}
    for lot in notice.lots:
        findings = rules.check_fields(notice, lot, profile, ctx.as_of)
        if not rules.certain_rejection(findings):
            return []
        reasons |= dict.fromkeys(f.reason for f in findings if f.status == "not_met")
    return list(reasons)


def _data(notice: Notice) -> list[UntrustedData]:
    """Give the agent all text, plus the fixed fields so it can spot contradictions."""
    data = [
        UntrustedData("notice.fields", f"Title: {notice.title}\nBuyer: {notice.buyer}"),
        *(UntrustedData(segment.id, segment.text) for segment in notice.segments),
    ]
    for lot in notice.lots:
        data.append(UntrustedData(f"{lot.id}.fields", _fields_text(notice, lot)))
        data += [UntrustedData(segment.id, segment.text) for segment in lot.segments]
    return data


def _fields_text(notice: Notice, lot: Lot) -> str:
    value = lot.value or notice.value
    return "\n".join(
        [
            f"CPV codes: {', '.join(lot.cpv or notice.cpv) or 'not given'}",
            f"Countries: {', '.join(lot.countries) or 'not given'}",
            f"Deadline: {lot.deadline or 'not given'}",
            f"Value: {f'{value.currency} {value.amount}' if value else 'not given'}",
        ]
    )


def _draft(
    notice: Notice,
    profile: CompanyProfile,
    ctx: RunContext,
    assessment: Assessment | None,
    lots: list[LotResult],
) -> TenderDraft:
    decision = rules.decide_tender(lots)
    findings = [finding for lot in lots for finding in lot.findings]
    deadlines = [lot.deadline for lot in notice.lots if lot.deadline]
    value = notice.value or (notice.lots[0].value if len(notice.lots) == 1 else None)
    has_value = value is not None or any(lot.value for lot in notice.lots)
    failed = {f.criterion for f in findings if f.status == "not_met"}
    opened = {
        finding.criterion
        for lot in lots
        if lot.decision == "needs_human"
        for finding in lot.findings
        if rules.needs_person(finding, profile)
    }
    return TenderDraft(
        notice=notice.number,
        url=notice.url,
        title=notice.title,
        buyer=notice.buyer,
        published=notice.published,
        decision=decision,
        relevance=rules.relevance(assessment) if assessment else None,
        failed_criteria=sorted(failed) if decision == "no_go" else [],
        open_criteria=sorted(opened) if decision == "needs_human" else [],
        summary=assessment.summary if assessment else "Rejected on the fixed fields of the notice.",
        submission_deadline=min(deadlines, default=None),
        estimated_value=value.amount if value else None,
        currency=value.currency if value else None,
        lots=lots,
        requirements=assessment.requirements if assessment else [],
        contradictions=assessment.contradictions if assessment else [],
        missing=[
            name
            for name, absent in (
                ("estimated_value", not has_value),
                ("submission_deadline", not deadlines),
                ("place_of_performance", not any(lot.countries for lot in notice.lots)),
            )
            if absent
        ],
        notes=rules.notes(notice, profile, ctx.as_of, lots),
    )


def _sources(draft: TenderDraft) -> Iterable[SourceRef]:
    for lot in draft.lots:
        for finding in lot.findings:
            yield from finding.sources
    yield from (requirement.source for requirement in draft.requirements)
    yield from (contradiction.source for contradiction in draft.contradictions)


def _is_literal(ref: SourceRef, notice: Notice) -> bool:
    """Compare without looking at line breaks and repeated spaces."""
    quote = " ".join(ref.quote.split())
    texts = {item.reference: item.text for item in _data(notice)}
    return bool(quote) and quote in " ".join(texts.get(ref.segment_id, "").split())
