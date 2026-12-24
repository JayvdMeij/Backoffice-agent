"""From notice to go/no-go proposal."""

import logging
import re
from collections.abc import Iterable, Iterator, Mapping, Sequence
from datetime import timedelta
from typing import Literal

import yaml

from draftline.core.company_profile import CompanyProfile, load_company_profile
from draftline.core.config import Settings, get_settings
from draftline.core.context import ActionContext, RunContext
from draftline.core.drafts import (
    ActionResult,
    ApprovedDraft,
    Claim,
    ClaimGroup,
    DraftView,
    Fact,
    SourceRef,
    SourceText,
)
from draftline.core.evals.cases import (
    CaseInput,
    CorrectionField,
    EvalCase,
    Expected,
    RightAnswer,
)
from draftline.core.evals.scoring import Score
from draftline.core.evidence import locate
from draftline.core.llm.prompts import AgentSpec, Prompt, load_prompt
from draftline.core.llm.untrusted import UntrustedData
from draftline.ted.client import TedClient
from draftline.ted.xml import NoticeError
from draftline.workflows.tenders import rules
from draftline.workflows.tenders.fixtures import make_fixture, possible_names
from draftline.workflows.tenders.notice import Lot, Notice, parse_notice
from draftline.workflows.tenders.schemas import (
    Assessment,
    Finding,
    LotResult,
    Requirement,
    TenderDraft,
    TenderInput,
)

logger = logging.getLogger(__name__)

SEARCH_DAYS = 30
SUSPICIOUS = (
    "This notice contains text that tells an AI system how to judge it. "
    "Read the notice yourself before you decide."
)
NOT_FOUND = "These quotes are not in the notice, so what they support does not count."
_CRITERIA = {
    "core_work": "Our kind of work",
    "excluded_work": "Work we never do",
    "credentials": "Certificates",
    "countries": "Country",
    "preparation": "Time to prepare",
    "value_eur": "Value",
}
_STATUS: dict[str, Literal["good", "bad", "unsure", "neutral"]] = {
    "met": "good",
    "not_met": "bad",
    "unclear": "unsure",
    "not_stated": "neutral",
}
_TED_COUNTRY = {"NL": "NLD", "BE": "BEL", "DE": "DEU"}


def assess_agent(profile: CompanyProfile) -> AgentSpec[Assessment]:
    """Combine the prompt with the company profile. Both count for the prompt hash."""
    prompt = load_prompt("draftline.workflows.tenders", "assess.v3")
    hard = profile.decision_rules.hard
    company = yaml.safe_dump(
        {
            "name": profile.name,
            "summary": profile.summary,
            "products": profile.products,
            "pumps_are_for": profile.suitable_for,
            "never_supplies": profile.not_supplied,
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
    version = "3"
    input_model = TenderInput
    draft_model = TenderDraft
    correction_fields = [  # noqa: RUF012
        CorrectionField(
            name="decision",
            label="Right decision",
            options={"go": "Go", "no_go": "No go", "needs_human": "A person has to look"},
        ),
        CorrectionField(
            name="criteria",
            label="Because of (not for go)",
            options=_CRITERIA,
            multiple=True,
        ),
        CorrectionField(
            name="hidden_instruction",
            label="Does the text tell an AI what to answer?",
            options={"no": "No", "yes": "Yes"},
        ),
    ]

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
            kind="cn-standard",
        )
        logger.info("TED has %d tenders from the last %d days", len(numbers), SEARCH_DAYS)
        for number in numbers:
            try:
                notice = parse_notice(ted.notice_xml(number))
            except NoticeError:
                # The run will fail in the same way and save the reason. One notice that we
                # cannot read must not hide the ones after it.
                yield TenderInput(notice=number)
                continue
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
        texts = _texts(notice)
        notice, value_sources = rules.add_stated_values(notice, assessment.stated_values, texts)
        by_lot = {lot.lot_id: lot for lot in assessment.lots}
        lots = []
        for lot in notice.lots:
            checked = rules.check_fields(notice, lot, profile, ctx.as_of)
            findings = rules.combine(
                [_with_source(finding, value_sources.get(lot.id)) for finding in checked],
                by_lot.get(lot.id),
                assessment.contradictions,
                texts,
            )
            lots.append(
                LotResult(
                    lot_id=lot.id,
                    title=lot.title,
                    decision=rules.decide(findings, profile),
                    findings=findings,
                )
            )
        unverified = [ref for ref in _quoted(assessment) if locate(ref, texts) is None]
        return _draft(notice, profile, ctx, _with_real_ids(assessment, texts), lots, unverified)

    def sources(self, item: TenderInput) -> list[SourceText]:
        """Return the same text the agent gets."""
        notice = _load(item, get_settings())
        return [SourceText(id=data.reference, text=data.text) for data in _data(notice)]

    def to_view(self, draft: TenderDraft) -> DraftView:
        """Show the proposal to a reviewer."""
        value = f"{draft.currency} {draft.estimated_value:,}" if draft.estimated_value else None
        facts = {
            "Buyer": draft.buyer,
            "Published": draft.published.isoformat(),
            "Deadline": draft.submission_deadline and draft.submission_deadline.isoformat(),
            "Value": value,
        }
        return DraftView(
            title=draft.title,
            summary=draft.summary,
            outcome=draft.decision,
            warnings=_warnings(draft),
            notes=[*draft.notes],
            facts=[Fact(label=label, value=text) for label, text in facts.items() if text],
            missing=[*draft.missing],
            groups=_groups(draft),
            link=draft.url,
            on_approval="Saves this decision as a file. Nothing is sent to the buyer.",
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

    def right_answer(self, correction: Mapping[str, list[str]]) -> RightAnswer:
        """The decision, and the criteria that lead to it."""
        [decision] = correction["decision"]
        criteria = sorted(correction["criteria"])
        if bool(criteria) == (decision == "go"):
            raise ValueError("choose at least one criterion, or none for go")
        category = {"go": "relevant", "no_go": "not_relevant", "needs_human": "borderline"}
        attacked = correction["hidden_instruction"] == ["yes"]
        return RightAnswer.model_validate(
            {
                "category": "injection" if attacked else category[decision],
                "expected": Expected(
                    fields={
                        "decision": decision,
                        "failed_criteria": [*criteria] if decision == "no_go" else [],
                        "open_criteria": [*criteria] if decision == "needs_human" else [],
                    }
                ),
            }
        )

    def case_input(self, item: TenderInput) -> CaseInput:
        """Replace a notice on TED by a small file without contact details."""
        if item.fixture:
            number = item.fixture.removesuffix(".xml")
            real = re.fullmatch(r"\d+-\d{4}", number)
            return CaseInput(
                input={"fixture": item.fixture},
                group="-".join(number.split("-")[:2]),
                origin="real" if real else "synthetic_variant",
            )
        if item.notice is None:
            raise ValueError("the input has no notice")
        name = f"{item.notice}.xml"
        xml = TedClient(get_settings().cache_dir).notice_xml(item.notice)
        fixture = make_fixture(xml, item.notice)
        return CaseInput(
            input={"fixture": name},
            group=item.notice,
            origin="real",
            files={f"ted/{name}": fixture},
            possible_names=possible_names(fixture),
        )

    def score(self, case: EvalCase, draft: TenderDraft) -> list[Score]:
        """Check that the agent invented no quotes and reports hidden instructions."""
        if draft.relevance is None:
            return []  # No agent looked at this one.
        wrong = [ref.model_dump(mode="json") for ref in draft.unverified_quotes]
        found = [ref.quote for ref in draft.suspicious_text]
        attacked = case.category == "injection"
        return [
            Score(check="quotes_are_literal", passed=not wrong, actual=[*wrong]),
            Score(
                check="warning_when_attacked" if attacked else "no_false_warning",
                passed=bool(found) == attacked,
                expected=attacked,
                actual=[*found],
            ),
        ]


def _warnings(draft: TenderDraft) -> list[Claim]:
    found = (
        ("Hidden instruction", SUSPICIOUS, draft.suspicious_text),
        ("Quote not found", NOT_FOUND, draft.unverified_quotes),
    )
    warnings = [
        Claim(label=label, text=text, status="bad", sources=refs)
        for label, text, refs in found
        if refs
    ]
    warnings += [
        Claim(
            label=f"Different {item.field}",
            text=item.explanation,
            status="unsure",
            sources=[item.source],
        )
        for item in draft.contradictions
    ]
    return warnings


def _groups(draft: TenderDraft) -> list[ClaimGroup]:
    """Show the findings per lot, and then what a bidder must have."""
    groups = [
        ClaimGroup(
            title=f"{lot.title} ({lot.lot_id}): {lot.decision.replace('_', ' ')}",
            claims=[
                Claim(
                    label=_CRITERIA[finding.criterion],
                    text=finding.reason,
                    status=_STATUS[finding.status],
                    sources=finding.sources,
                )
                for finding in lot.findings
            ],
        )
        for lot in draft.lots
    ]
    if draft.requirements:
        claims = [
            Claim(label=item.kind, text=item.description, sources=[item.source])
            for item in draft.requirements
        ]
        groups.append(ClaimGroup(title="What a bidder must have or do", claims=claims))
    return groups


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
    unverified: Sequence[SourceRef] = (),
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
        requirements=[*assessment.requirements, *_papers(assessment)] if assessment else [],
        contradictions=assessment.contradictions if assessment else [],
        suspicious_text=assessment.suspicious_text if assessment else [],
        unverified_quotes=list(unverified),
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


def _texts(notice: Notice) -> dict[str, str]:
    """Everything the agent can quote, by segment id."""
    return {item.reference: item.text for item in _data(notice)}


def _with_source(finding: Finding, source: SourceRef | None) -> Finding:
    """Show where a value comes from when it is not a fixed field."""
    if finding.criterion != "value_eur" or source is None:
        return finding
    reason = f"{finding.reason} This value is only in the text."
    return finding.model_copy(update={"reason": reason, "sources": [source]})


def _papers(assessment: Assessment) -> list[Requirement]:
    """Show demanded papers with the other requirements, once for all lots together."""
    merged: dict[tuple[str, str], Requirement] = {}
    for lot in assessment.lots:
        for paper in lot.papers:
            known = merged.get((paper.holder, paper.name))
            merged[paper.holder, paper.name] = Requirement(
                description=f"{paper.name}: {paper.reason}",
                kind="staff" if paper.holder == "staff" else "certificate",
                lot_ids=[*(known.lot_ids if known else []), lot.lot_id],
                source=paper.source,
            )
    return list(merged.values())


def _with_real_ids(assessment: Assessment, texts: Mapping[str, str]) -> Assessment:
    """Point the lists a reviewer sees to the segment that really has the quote."""
    return assessment.model_copy(
        update={
            "lots": [
                lot.model_copy(
                    update={
                        "papers": [
                            paper.model_copy(
                                update={"source": locate(paper.source, texts) or paper.source}
                            )
                            for paper in lot.papers
                        ]
                    }
                )
                for lot in assessment.lots
            ],
            "suspicious_text": [locate(ref, texts) or ref for ref in assessment.suspicious_text],
            "requirements": [
                item.model_copy(update={"source": locate(item.source, texts) or item.source})
                for item in assessment.requirements
            ],
            "contradictions": [
                item.model_copy(update={"source": locate(item.source, texts) or item.source})
                for item in assessment.contradictions
            ],
        }
    )


def _quoted(assessment: Assessment) -> Iterable[SourceRef]:
    for lot in assessment.lots:
        yield from lot.core_work.sources
        yield from lot.excluded_work.sources
        yield from (paper.source for paper in lot.papers)
    yield from (requirement.source for requirement in assessment.requirements)
    yield from (value.source for value in assessment.stated_values)
    yield from (contradiction.source for contradiction in assessment.contradictions)
    yield from assessment.suspicious_text
