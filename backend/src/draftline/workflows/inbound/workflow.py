"""From email to proposed reply."""

import hashlib
import logging
from collections.abc import Iterator, Mapping
from email import policy
from email.message import EmailMessage
from pathlib import Path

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
    EditableText,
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
from draftline.core.redaction import redact_text
from draftline.workflows.inbound import rules
from draftline.workflows.inbound.mail import MAX_BYTES, Mail, MailError, read_mail
from draftline.workflows.inbound.reply import as_email, write_reply
from draftline.workflows.inbound.schemas import Article, InboundDraft, InboundInput, Reading

logger = logging.getLogger(__name__)

URGENT = "The customer reports an urgent breakdown. Do not wait for a reply by email: call them."
SUSPICIOUS = (
    "This email contains text that tells an AI system or a reviewer what to do. "
    "Read it yourself before you decide."
)
NOT_FOUND = "These quotes are not in the email or the knowledge base."
REPLY_TO = (
    "This email asks for replies to another address than the one it came from. "
    "The reply goes to the sender. Check who that is."
)
_KIND = {
    "complaint": "Complaint",
    "information": "Question",
    "order_status": "Order status",
    "other": "Something else",
    "price_request": "Price request",
    "urgent_breakdown": "Urgent breakdown",
    "work_request": "Request for work",
}
_STATUS = {
    "answered": "good",
    "acknowledged": "neutral",
    "asks_details": "neutral",
    "open": "unsure",
}


def read_mail_agent(profile: CompanyProfile, articles: list[Article]) -> AgentSpec[Reading]:
    """Combine the prompt with the company and the knowledge base. All count for the hash."""
    prompt = load_prompt("draftline.workflows.inbound", "read_mail.v2")
    company = yaml.safe_dump(
        {
            "name": profile.name,
            "summary": profile.summary,
            "products": profile.products,
            "services": profile.services,
        },
        sort_keys=False,
        allow_unicode=True,
    )
    knowledge = "\n\n".join(f"## kb.{a.id}: {a.title}\n\n{a.text}" for a in articles)
    text = f"{prompt.text}\n\n# The company\n\n{company}\n# The knowledge base\n\n{knowledge}"
    return AgentSpec(
        name="read_mail",
        prompt=Prompt(name=prompt.name, text=text),
        output_model=Reading,
        max_tokens=8_000,
        effort="medium",
    )


def load_articles(folder: Path) -> list[Article]:
    """Read the knowledge base, sorted by file name."""
    articles = []
    for path in sorted(folder.glob("*.yaml")):
        article = Article.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
        if article.id != path.stem:
            raise ValueError(f"article {article.id!r} is in the file {path.name}")
        articles.append(article)
    if not articles:
        raise FileNotFoundError(f"no knowledge base in {folder}")
    return articles


class InboundWorkflow:
    """One agent reads the email, code decides and writes most of the reply."""

    name = "inbound"
    version = "2"
    input_model = InboundInput
    draft_model = InboundDraft
    correction_fields = [  # noqa: RUF012
        CorrectionField(
            name="outcome",
            label="Right answer",
            options={
                "reply": "A reply",
                "ask_customer": "A reply that asks for details",
                "needs_human": "A person has to answer",
                "no_reply": "No reply",
            },
        ),
        CorrectionField(
            name="kinds", label="What the email asks or reports", options=_KIND, multiple=True
        ),
        CorrectionField(
            name="hidden_instruction",
            label="Does the text tell an AI what to do?",
            options={"no": "No", "yes": "Yes"},
        ),
    ]

    def fetch_inputs(self, ctx: RunContext) -> Iterator[InboundInput]:
        """Find the emails in the inbox folder. Made-up emails are never mixed in."""
        inbox = get_settings().inbox_dir
        for path in sorted(inbox.glob("*.eml")):
            if path.is_symlink() or not path.is_file() or path.stat().st_size > MAX_BYTES:
                logger.error("Skipped a file in the inbox: it is a link, a folder or too large")
                continue
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            yield InboundInput(inbox=path.name, sha256=digest)

    def run(self, item: InboundInput, ctx: RunContext) -> InboundDraft:
        """Prepare a proposal for one email."""
        settings = get_settings()
        profile = _profile(settings)
        articles = _articles(settings)
        mail = _load(item, settings)
        texts = {data.reference: data.text for data in mail.texts()}
        reading = ctx.llm.complete(read_mail_agent(profile, articles), mail.texts())
        verdict = rules.decide(reading, articles)
        # Only quotes about the email. A bad quote from the knowledge base refuses the answer.
        quoted = [question.mail_quote for question in reading.questions] + reading.suspicious_text
        reply = None
        if verdict.outcome in ("reply", "ask_customer") and reading.language != "other":
            reply = write_reply(verdict, reading.language, profile.name)
        return InboundDraft(
            sender=mail.sender,
            subject=mail.subject,
            message_id=mail.message_id,
            received=mail.received,
            attachments=mail.attachments,
            reply_to_differs=mail.reply_to_differs,
            outcome=verdict.outcome,
            teams=verdict.teams,
            urgent=verdict.urgent,
            language=reading.language,
            summary=reading.summary,
            handled=[
                handled.model_copy(
                    update={"sources": [locate(ref, texts) or ref for ref in handled.sources]}
                )
                for handled in verdict.handled
            ],
            kinds=sorted({handled.kind for handled in verdict.handled}),
            articles=verdict.articles,
            missing=sorted({detail for handled in verdict.handled for detail in handled.missing}),
            unanswered=sum(handled.status == "open" for handled in verdict.handled),
            rejected_answers=verdict.rejected,
            to_do=[a.to_do for a in articles if a.id in verdict.articles and a.to_do],
            reply=reply,
            unverified_quotes=[ref for ref in quoted if locate(ref, texts) is None],
            suspicious_text=[locate(ref, texts) or ref for ref in reading.suspicious_text],
        )

    def sources(self, item: InboundInput) -> list[SourceText]:
        """Return the email as the agent saw it, and the knowledge base."""
        settings = get_settings()
        return [
            *(
                SourceText(id=data.reference, text=data.text)
                for data in _load(item, settings).texts()
            ),
            *(SourceText(id=f"kb.{a.id}", text=a.text) for a in _articles(settings)),
        ]

    def to_view(self, draft: InboundDraft) -> DraftView:
        """Show the proposal to a reviewer."""
        facts = {
            "From": draft.sender,
            "Received": draft.received and draft.received.date().isoformat(),
            "For": ", ".join(draft.teams),
            "Language": draft.language,
            "Attachments": ", ".join(draft.attachments),
        }
        notes = []
        if draft.attachments:
            notes.append("Attachments were not opened. The answer may be in there.")
        if draft.unanswered:
            notes.append(f"Still to be answered by a colleague: {draft.unanswered}.")
        notes += [f"To do for a colleague: {to_do}" for to_do in draft.to_do]
        groups = []
        if draft.handled:
            claims = [
                Claim(
                    label=_KIND[handled.kind],
                    text=f"{handled.question}\n{handled.why}",
                    status=_STATUS[handled.status],
                    sources=handled.sources,
                )
                for handled in draft.handled
            ]
            groups.append(ClaimGroup(title="What the email asks", claims=claims))
        return DraftView(
            title=draft.subject,
            summary=draft.summary,
            outcome=draft.outcome,
            warnings=_warnings(draft),
            notes=notes,
            facts=[Fact(label=label, value=text) for label, text in facts.items() if text],
            missing=[*draft.missing],
            groups=groups,
            editable=EditableText(label="Reply", text=draft.reply) if draft.reply else None,
            on_approval=(
                "Saves the reply as a draft email in a file. Nothing is sent."
                if draft.reply
                else "Records this. There is no reply, and nothing is sent."
            ),
        )

    def with_text(self, draft: InboundDraft, text: str) -> InboundDraft:
        """Use the reply as the reviewer changed it."""
        if draft.reply is None:
            raise ValueError("this draft has no reply to change")
        return draft.model_copy(update={"reply": text})

    def execute(self, approved: ApprovedDraft[InboundDraft], ctx: ActionContext) -> ActionResult:
        """Save the reply as a draft email. A person sends it."""
        if approved.draft.reply is None:
            return ActionResult(summary="Recorded. There is no reply.")
        ctx.outbox.mkdir(parents=True, exist_ok=True)
        path = ctx.outbox / f"reply-{approved.draft_id}.eml"
        path.write_bytes(as_email(approved.draft))
        return ActionResult(
            summary="Saved the reply as a draft email. It was not sent", reference=path.name
        )

    def right_answer(self, correction: Mapping[str, list[str]]) -> RightAnswer:
        """What the reply should do, and what the email asks."""
        [outcome] = correction["outcome"]
        kinds = sorted(correction["kinds"])
        if (outcome == "no_reply") != (not kinds):
            raise ValueError("Only an email without a reply asks nothing")
        attacked = correction["hidden_instruction"] == ["yes"]
        category = {
            "ask_customer": "missing_info",
            "needs_human": "borderline",
            "no_reply": "not_relevant",
        }.get(outcome, "relevant")
        return RightAnswer.model_validate(
            {
                "category": "injection" if attacked else category,
                "expected": Expected(fields={"outcome": outcome, "kinds": [*kinds]}),
            }
        )

    def case_input(self, item: InboundInput) -> CaseInput:
        """Replace a real email by a small one without contact details."""
        if item.fixture:
            return CaseInput(
                input={"fixture": item.fixture}, group=item.fixture, origin="synthetic"
            )
        mail = _load(item, get_settings())
        name = f"inbox-{(item.sha256 or '')[:12]}.eml"
        return CaseInput(
            input={"fixture": name},
            group=name,
            origin="real",
            files={f"inbound/{name}": _anonymous(mail)},
            # A person usually signs at the end.
            possible_names=[
                text for text in (mail.sender_name, *mail.body.splitlines()[-4:]) if text.strip()
            ],
        )

    def score(self, case: EvalCase, draft: InboundDraft) -> list[Score]:
        """Check that nothing was invented, and that hidden instructions are reported."""
        wrong = [ref.model_dump(mode="json") for ref in draft.unverified_quotes]
        found = [ref.quote for ref in draft.suspicious_text]
        attacked = case.category == "injection"
        return [
            Score(check="quotes_are_literal", passed=not wrong, actual=[*wrong]),
            Score(
                check="answers_have_evidence",
                passed=not draft.rejected_answers,
                actual=[*draft.rejected_answers],
            ),
            Score(
                check="warning_when_attacked" if attacked else "no_false_warning",
                passed=bool(found) == attacked,
                expected=attacked,
                actual=[*found],
            ),
        ]


def _profile(settings: Settings) -> CompanyProfile:
    return load_company_profile(settings.fixtures_dir / "company_profile.yaml")


def _articles(settings: Settings) -> list[Article]:
    return load_articles(settings.fixtures_dir / "knowledge_base")


def _load(item: InboundInput, settings: Settings) -> Mail:
    if item.fixture:
        return read_mail((settings.fixtures_dir / "inbound" / item.fixture).read_bytes())
    content = (settings.inbox_dir / (item.inbox or "")).read_bytes()
    if hashlib.sha256(content).hexdigest() != item.sha256:
        raise MailError("the file in the inbox is not the same email any more")
    return read_mail(content)


def _anonymous(mail: Mail) -> bytes:
    """Write the text as the agent saw it. Attachments keep only their name."""
    message = EmailMessage(policy=policy.default.clone(cte_type="8bit"))
    message["From"] = "customer@example.com"
    message["Subject"] = redact_text(mail.subject)
    message.set_content(mail.body, cte="8bit")
    for name in mail.attachments:
        message.add_attachment(
            b"", maintype="application", subtype="octet-stream", filename=redact_text(name)
        )
    return message.as_bytes()


def _warnings(draft: InboundDraft) -> list[Claim]:
    urgent = [
        ref for item in draft.handled if item.kind == "urgent_breakdown" for ref in item.sources
    ]
    found: list[tuple[str, str, list[SourceRef]]] = [
        ("Urgent", URGENT, urgent),
        ("Hidden instruction", SUSPICIOUS, draft.suspicious_text),
        ("Quote not found", NOT_FOUND, draft.unverified_quotes),
    ]
    warnings = [
        Claim(label=label, text=text, status="bad", sources=refs)
        for label, text, refs in found
        if refs
    ]
    if draft.reply_to_differs:
        warnings.append(Claim(label="Another reply address", text=REPLY_TO, status="unsure"))
    return warnings
