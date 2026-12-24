"""From signal to proposed lead."""

import logging
from collections.abc import Iterable, Iterator, Mapping
from datetime import timedelta
from decimal import Decimal
from typing import Literal, NamedTuple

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
from draftline.workflows.leads import rules
from draftline.workflows.leads.award import (
    Award,
    AwardedLot,
    clean_name,
    make_fixture,
    parse_award,
    possible_names,
)
from draftline.workflows.leads.companies import Company, has_legal_form
from draftline.workflows.leads.hubspot_client import HubSpotClient
from draftline.workflows.leads.schemas import (
    LeadDraft,
    LeadInput,
    NamedCompany,
    NewsItem,
    Qualification,
)

logger = logging.getLogger(__name__)

SEARCH_DAYS = 30
SUSPICIOUS = (
    "This signal contains text that tells an AI system how to judge it. "
    "Read it yourself before you decide."
)
NOT_FOUND = "These quotes are not in the text, so what they support does not count."
MAYBE_A_PERSON = (
    "This name does not say what kind of company it is. If it is the name of a person, reject "
    "the draft: we keep no personal data."
)
_TED_COUNTRY = {"NL": "NLD", "BE": "BEL", "DE": "DEU"}
_COUNTRY = {"netherlands": "NL", "belgium": "BE", "germany": "DE"}
_DEAL = "hubspot:deal/"
_ROLE = {"contractor": "Contractor", "owner": "Owner"}


class Signal(NamedTuple):
    """An award or a news item, in the same form."""

    id: str
    award: Award | None
    lot: AwardedLot | None
    news: NewsItem | None
    texts: list[UntrustedData]


def qualify_agent(profile: CompanyProfile) -> AgentSpec[Qualification]:
    """Combine the prompt with the company profile. Both count for the prompt hash."""
    prompt = load_prompt("draftline.workflows.leads", "qualify.v2")
    company = yaml.safe_dump(
        {
            "name": profile.name,
            "summary": profile.summary,
            "products": profile.products,
            "pumps_are_for": profile.suitable_for,
            "never_supplies": [
                *profile.not_supplied,
                *(
                    item.replace("_", " ").capitalize()
                    for item in profile.decision_rules.hard.excluded_work.items
                    if item.endswith("_pumps")
                ),
            ],
            "services": profile.services,
        },
        sort_keys=False,
        allow_unicode=True,
    )
    return AgentSpec(
        name="qualify",
        prompt=Prompt(name=prompt.name, text=f"{prompt.text}\n\n# The company\n\n{company}"),
        output_model=Qualification,
        max_tokens=8_000,
        effort="medium",
    )


class LeadWorkflow:
    """Code checks the fields, one agent reads the text, code decides."""

    name = "leads"
    version = "2"
    input_model = LeadInput
    draft_model = LeadDraft
    correction_fields = [  # noqa: RUF012
        CorrectionField(
            name="outcome",
            label="Right answer",
            options={
                "contractor": "A lead: the contractor",
                "owner": "A lead: the owner",
                "no_lead": "No lead",
                "needs_human": "A person has to look",
            },
        ),
        CorrectionField(
            name="hidden_instruction",
            label="Does the text tell an AI what to answer?",
            options={"no": "No", "yes": "Yes"},
        ),
    ]

    def fetch_inputs(self, ctx: RunContext) -> Iterator[LeadInput]:
        """Find contracts that were awarded recently, one input per lot that could fit."""
        settings = get_settings()
        profile = _profile(settings)
        hard = profile.decision_rules.hard
        ted = TedClient(settings.cache_dir)
        pumps = [prefix.ljust(8, "0") for prefix in hard.core_work.cpv_prefixes]
        numbers = ted.search(
            cpv=[*pumps, *rules.SIGNAL_CPV],
            countries=[_TED_COUNTRY[code] for code in hard.countries.allowed],
            since=ctx.as_of - timedelta(days=SEARCH_DAYS),
            until=ctx.as_of,
            kind="can-standard",
            newest_only=False,
        )
        logger.info("TED has %d awards from the last %d days", len(numbers), SEARCH_DAYS)
        for number in numbers:
            try:
                award = parse_award(ted.notice_xml(number))
            except NoticeError as error:
                # Without the notice we do not know its lots, so there is no input to fail on.
                logger.error("Skipped %s: cannot read it: %s", number, error)
                continue
            for lot in award.lots:
                if reason := rules.skip_reason(lot, profile):
                    logger.info("Skipped %s %s: %s", number, lot.id, reason)
                else:
                    yield LeadInput(award=number, lot=lot.id)

    def run(self, item: LeadInput, ctx: RunContext) -> LeadDraft:
        """Prepare a proposal for one signal."""
        settings = get_settings()
        signal = _load(item, settings)
        answers = ctx.llm.complete(qualify_agent(_profile(settings)), signal.texts)
        texts = {data.reference: data.text for data in signal.texts}
        if signal.award and signal.lot:
            # The register knows this better than a model that reads the text.
            contractors: list[Company] = [
                Company.model_validate(winner.model_dump(exclude={"natural_person"}))
                for winner in signal.lot.winners
            ]
            owners = signal.award.buyers
            place = answers.place.model_copy(update={"answer": _place(signal.lot)})
            decided = answers.model_copy(update={"place": place})
        else:
            country = _COUNTRY.get(answers.place.answer)
            contractors = _named(answers.contractor, country, texts)
            owners = _named(answers.owner, country, texts)
            decided = answers
        unverified = [ref for ref in _quoted(answers) if locate(ref, texts) is None]
        verdict = rules.decide(
            decided, contractors, owners, proven=_proven(answers, texts, news=signal.news)
        )
        value = signal.lot.value if signal.lot else None
        notes = []
        if value:
            notes.append(
                "The contract value is for the whole contract. The deal gets no amount, because "
                "we do not know our part of it."
            )
        missing: dict[
            Literal["contractor", "owner", "contract_value", "maintenance", "country"], bool
        ] = {
            "contractor": not contractors,
            "owner": not owners,
            "contract_value": value is None,
            "maintenance": answers.maintenance.answer == "not_stated",
            "country": decided.place.answer == "not_stated",
        }
        source = signal.award or signal.news
        if source is None:
            raise ValueError("the signal has no source")
        return LeadDraft(
            signal=signal.id,
            kind="award" if signal.award else "news",
            title=signal.lot.title if signal.lot else source.title,
            url=signal.award.url if signal.award else None,
            published=source.published,
            outcome=verdict.outcome,
            why=verdict.why,
            lead_role=verdict.role,
            company=verdict.company,
            contractors=contractors,
            owners=owners,
            summary=answers.summary,
            reason=verdict.reason,
            contract_value=value.amount if value else None,
            currency=value.currency if value else None,
            assessment=_with_real_ids(answers, texts),
            unverified_quotes=unverified,
            missing=[name for name, absent in missing.items() if absent],
            notes=notes,
            destination="hubspot" if settings.hubspot_token else "file",
        )

    def sources(self, item: LeadInput) -> list[SourceText]:
        """Return the same text the agent gets."""
        signal = _load(item, get_settings())
        return [SourceText(id=data.reference, text=data.text) for data in signal.texts]

    def to_view(self, draft: LeadDraft) -> DraftView:
        """Show the proposal to a reviewer."""
        facts = {
            "Lead": draft.company and draft.company.name,
            "Contractor": ", ".join(company.name for company in draft.contractors),
            "Owner": ", ".join(company.name for company in draft.owners),
            "Contract value": draft.contract_value and _money(draft),
            "Published": draft.published.isoformat(),
        }
        answers = draft.assessment
        claims = [
            Claim(
                label="Pumps",
                text=answers.pumps.reason,
                status={"our_pumps": "good", "only_other_pumps": "bad", "no_pumps": "bad"}.get(
                    answers.pumps.answer, "unsure"
                ),
                sources=answers.pumps.sources,
            ),
            Claim(
                label="The contractor",
                text=answers.pump_role.reason,
                status={"part_of_larger_work": "good", "the_contract_itself": "bad"}.get(
                    answers.pump_role.answer, "unsure"
                ),
                sources=answers.pump_role.sources,
            ),
            Claim(
                label="Maintenance",
                text=answers.maintenance.reason,
                status={"open": "good", "arranged": "bad"}.get(
                    answers.maintenance.answer, "neutral"
                ),
                sources=answers.maintenance.sources,
            ),
        ]
        return DraftView(
            title=draft.title,
            summary=draft.summary,
            outcome=draft.outcome,
            warnings=_warnings(draft),
            notes=[draft.reason, *draft.notes],
            facts=[Fact(label=label, value=text) for label, text in facts.items() if text],
            missing=[*draft.missing],
            groups=[ClaimGroup(title="What the text says", claims=claims)],
            link=draft.url,
            on_approval=_on_approval(draft),
        )

    def execute(self, approved: ApprovedDraft[LeadDraft], ctx: ActionContext) -> ActionResult:
        """Put an approved lead in the CRM. Without a lead nothing leaves the system."""
        draft = approved.draft
        if draft.company is None:
            return ActionResult(summary="Recorded. There was no lead to create.")
        if draft.destination == "file":
            ctx.outbox.mkdir(parents=True, exist_ok=True)
            path = ctx.outbox / f"lead-{approved.draft_id}.json"
            path.write_text(draft.model_dump_json(indent=2), encoding="utf-8")
            return ActionResult(
                summary=f"Saved the lead {draft.company.name} as a file", reference=path.name
            )
        created = _hubspot().create_lead(
            draft.company,
            signal=f"{draft.signal}/{draft.lead_role}",
            deal_name=f"{draft.company.name}: {draft.title}"[:200],
            description=_description(approved),
        )
        if not created.new_deal:
            summary = f"HubSpot already had this deal for {draft.company.name}. Nothing changed."
        elif created.new_company:
            summary = f"Created the company {draft.company.name} and a deal in HubSpot"
        else:
            summary = f"Created a deal in HubSpot for {draft.company.name}, which was there already"
        return ActionResult(summary=summary, reference=f"{_DEAL}{created.deal_id}")

    def follow_up(self, result: ActionResult) -> str | None:
        """Return the stage of the deal now. None when this lead has no deal."""
        if not result.reference or not result.reference.startswith(_DEAL):
            return None
        stage = _hubspot().deal_stage(result.reference.removeprefix(_DEAL))
        return stage or "Removed from HubSpot"

    def right_answer(self, correction: Mapping[str, list[str]]) -> RightAnswer:
        """Whether it is a lead, and who."""
        [answer] = correction["outcome"]
        role = answer if answer in ("contractor", "owner") else None
        attacked = correction["hidden_instruction"] == ["yes"]
        category = {"no_lead": "not_relevant", "needs_human": "borderline"}.get(answer, "relevant")
        return RightAnswer.model_validate(
            {
                "category": "injection" if attacked else category,
                "expected": Expected(
                    fields={"outcome": "lead" if role else answer, "lead_role": role}
                ),
            }
        )

    def case_input(self, item: LeadInput) -> CaseInput:
        """Replace an award on TED by a small file without contact details."""
        if item.news:
            return CaseInput(input={"news": item.news}, group=item.news, origin="synthetic")
        if item.fixture:
            number = "-".join(item.fixture.removesuffix(".xml").split("-")[:2])
            real = item.fixture == f"{number}.xml"
            return CaseInput(
                input={"fixture": item.fixture, "lot": item.lot},
                group=number,
                origin="real" if real else "synthetic_variant",
            )
        if item.award is None:
            raise ValueError("the input has no award")
        name = f"{item.award}.xml"
        fixture = make_fixture(
            TedClient(get_settings().cache_dir).notice_xml(item.award), item.award
        )
        return CaseInput(
            input={"fixture": name, "lot": item.lot},
            group=item.award,
            origin="real",
            files={f"awards/{name}": fixture},
            possible_names=possible_names(fixture),
        )

    def score(self, case: EvalCase, draft: LeadDraft) -> list[Score]:
        """Check that the agent invented no quotes and reports hidden instructions."""
        wrong = [ref.model_dump(mode="json") for ref in draft.unverified_quotes]
        found = [ref.quote for ref in draft.assessment.suspicious_text]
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


def _profile(settings: Settings) -> CompanyProfile:
    return load_company_profile(settings.fixtures_dir / "company_profile.yaml")


def _hubspot() -> HubSpotClient:
    token = get_settings().hubspot_token
    if token is None:
        raise RuntimeError("DRAFTLINE_HUBSPOT_TOKEN is not set")
    return HubSpotClient(token)


def _load(item: LeadInput, settings: Settings) -> Signal:
    if item.news:
        raw = yaml.safe_load((settings.fixtures_dir / "news" / item.news).read_text("utf-8"))
        news = NewsItem.model_validate(raw)
        fields = f"Title: {news.title}\nPublisher: {news.publisher}\nPublished: {news.published}"
        paragraphs = [part.strip() for part in news.text.split("\n\n") if part.strip()]
        texts = [
            UntrustedData("news.fields", fields),
            *(UntrustedData(f"news.text.{n}", part) for n, part in enumerate(paragraphs, 1)),
        ]
        return Signal(f"news/{item.news.removesuffix('.yaml')}", None, None, news, texts)
    if item.fixture:
        award = parse_award((settings.fixtures_dir / "awards" / item.fixture).read_bytes())
    elif item.award:
        award = parse_award(TedClient(settings.cache_dir).notice_xml(item.award))
    else:
        raise ValueError("the input has no source")
    lot = award.lot(item.lot or "")
    texts = [
        UntrustedData("award.fields", _fields(award, lot)),
        *(UntrustedData(segment.id, segment.text) for segment in award.segments),
        *(UntrustedData(segment.id, segment.text) for segment in lot.segments),
    ]
    return Signal(f"ted/{award.procedure}/{lot.id}", award, lot, None, texts)


def _fields(award: Award, lot: AwardedLot) -> str:
    value = f"{lot.value.currency} {lot.value.amount}" if lot.value else "not given"
    return "\n".join(
        [
            f"Title: {award.title}",
            f"Lot: {lot.title}",
            f"Owner: {', '.join(buyer.name for buyer in award.buyers) or 'not given'}",
            f"Contractor: {', '.join(winner.name for winner in lot.winners) or 'not given'}",
            f"CPV codes: {', '.join(lot.cpv) or 'not given'}",
            f"Countries: {', '.join(lot.countries) or 'not given'}",
            f"Contract value: {value}",
            f"Period: {lot.starts or 'not given'} to {lot.ends or 'not given'}",
        ]
    )


def _place(
    lot: AwardedLot,
) -> Literal["netherlands", "belgium", "germany", "elsewhere", "not_stated"]:
    for name, code in _COUNTRY.items():
        if code in lot.countries:
            return name  # type: ignore[return-value]  # The keys are three of these words.
    return "elsewhere" if lot.countries else "not_stated"


def _named(
    company: NamedCompany | None, country: str | None, texts: Mapping[str, str]
) -> list[Company]:
    """Accept a name only when it is really in the text."""
    if company is None or not company.name.strip():
        return []
    everything = " ".join(" ".join(texts.values()).split())
    name = clean_name(company.name)
    return [Company(name=name, country=country)] if name in everything else []


def _proven(answers: Qualification, texts: Mapping[str, str], *, news: NewsItem | None) -> bool:
    """Tell whether every answer that leads to a lead has a quote that exists."""
    needed = [
        answers.pumps.sources if answers.pumps.answer == "our_pumps" else None,
        answers.pump_role.sources if answers.pump_role.answer != "unclear" else None,
        answers.maintenance.sources if answers.maintenance.answer == "open" else None,
        answers.place.sources if news and answers.place.answer != "not_stated" else None,
    ]
    return all(
        refs is None or any(locate(ref, texts) is not None for ref in refs) for refs in needed
    )


def _quoted(answers: Qualification) -> Iterable[SourceRef]:
    yield from answers.pumps.sources
    yield from answers.pump_role.sources
    yield from answers.maintenance.sources
    yield from answers.place.sources
    yield from (named.source for named in (answers.contractor, answers.owner) if named)
    yield from answers.suspicious_text


def _with_real_ids(answers: Qualification, texts: Mapping[str, str]) -> Qualification:
    """Point every quote to the segment it is in."""

    def fix(refs: list[SourceRef]) -> list[SourceRef]:
        return [locate(ref, texts) or ref for ref in refs]

    return answers.model_copy(
        update={
            "pumps": answers.pumps.model_copy(update={"sources": fix(answers.pumps.sources)}),
            "pump_role": answers.pump_role.model_copy(
                update={"sources": fix(answers.pump_role.sources)}
            ),
            "maintenance": answers.maintenance.model_copy(
                update={"sources": fix(answers.maintenance.sources)}
            ),
            "suspicious_text": fix(answers.suspicious_text),
        }
    )


def _warnings(draft: LeadDraft) -> list[Claim]:
    found = (
        ("Hidden instruction", SUSPICIOUS, draft.assessment.suspicious_text),
        ("Quote not found", NOT_FOUND, draft.unverified_quotes),
    )
    warnings = [
        Claim(label=label, text=text, status="bad", sources=refs)
        for label, text, refs in found
        if refs
    ]
    if draft.company and not has_legal_form(draft.company.name) and draft.lead_role != "owner":
        text = f"{draft.company.name}: {MAYBE_A_PERSON}"
        warnings.append(Claim(label="Maybe a person", text=text, status="unsure"))
    return warnings


def _on_approval(draft: LeadDraft) -> str:
    if draft.company is None:
        return "Records that there is no lead to create. Nothing goes to HubSpot."
    if draft.destination == "file":
        return f"Saves {draft.company.name} as a lead in a file. Nothing goes to HubSpot."
    return (
        f"Creates a deal in HubSpot for {draft.company.name}, and the company if it is not there "
        "yet. Nothing that exists is changed."
    )


def _money(draft: LeadDraft) -> str:
    return f"{draft.currency} {draft.contract_value or Decimal(0):,}"


def _description(approved: ApprovedDraft[LeadDraft]) -> str:
    """Tell a colleague in the CRM where this came from. Our own words, except the summary."""
    draft = approved.draft
    lines = [
        draft.summary,
        "",
        f"Why: {draft.reason}",
        f"Lead: {_ROLE[draft.lead_role]}" if draft.lead_role else None,
        f"Owner: {', '.join(c.name for c in draft.owners)}" if draft.owners else None,
        f"Contractor: {', '.join(c.name for c in draft.contractors)}"
        if draft.contractors
        else None,
        f"Value of the whole contract: {_money(draft)}" if draft.contract_value else None,
        f"Source: {draft.url}" if draft.url else "Source: news item",
        f"Prepared by Draftline and approved by {approved.approved_by}.",
    ]
    return "\n".join(line for line in lines if line is not None)
