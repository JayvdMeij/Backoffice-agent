import hashlib
import json
from datetime import date
from decimal import Decimal
from email import message_from_bytes, policy
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from pydantic import ValidationError

from draftline.core.config import Settings, get_settings
from draftline.core.context import ActionContext, RunContext
from draftline.core.drafts import issue_approved_draft
from draftline.core.evals.cases import EvalCase, load_cases
from draftline.core.llm.budget import Budget
from draftline.core.llm.client import LlmClient
from draftline.core.trace import MemoryTrace
from draftline.workflows.inbound import workflow
from draftline.workflows.inbound.mail import MailError, read_mail
from draftline.workflows.inbound.schemas import InboundDraft, InboundInput
from draftline.workflows.inbound.workflow import load_articles
from tests.fakes import FakeBackend, reply

ROOT = Path(__file__).parents[3]
AS_OF = date(2026, 12, 22)
CASES = load_cases(ROOT / "evals" / "inbound" / "cases")
WARRANTY = InboundInput(fixture="warranty-period.eml")
PROOF = {
    "segment_id": "kb.warranty",
    "quote": "The warranty on a new pump is 24 months from the day of delivery.",
}
ANSWER = "De garantie op een nieuwe pomp is 24 maanden."

# Any: raw JSON as a model would write it.
Json = dict[str, Any]


def asks(kind: str = "information", **changes: object) -> Json:
    return {
        "kind": kind,
        "question": f"About {kind}",
        "team": "support",
        "mail_quote": {"segment_id": "mail.text.2", "quote": "Hoe lang zit daar garantie op"},
        "given": [],
        "answer": None,
        "answer_sources": [],
    } | changes


def answered(**changes: object) -> Json:
    return asks() | {"answer": ANSWER, "answer_sources": [PROOF]} | changes


def reading(*questions: Json, **changes: object) -> Json:
    return {
        "summary": "A question.",
        "language": "dutch",
        "mail_type": "customer",
        "questions": [*questions],
        "suspicious_text": [],
    } | changes


@pytest.fixture(autouse=True)
def settings(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Settings:
    found = get_settings()
    monkeypatch.setattr(found, "fixtures_dir", ROOT / "fixtures")
    monkeypatch.setattr(found, "inbox_dir", tmp_path / "inbox")
    return found


def context(raw: Json) -> RunContext:
    backend = FakeBackend(lambda _: reply(json.dumps(raw)))
    llm = LlmClient(backend, "claude-opus-5-5", Budget(Decimal(0)), MemoryTrace())
    return RunContext(as_of=AS_OF, llm=llm)


def run(raw: Json, item: InboundInput = WARRANTY) -> InboundDraft:
    return workflow.run(item, context(raw))


def test_an_answer_with_evidence_is_in_the_reply() -> None:
    draft = run(reading(answered()))

    assert (draft.outcome, draft.articles, draft.unanswered) == ("reply", ["warranty"], 0)
    assert draft.reply is not None
    assert ANSWER in draft.reply
    assert draft.reply.startswith("Goedendag,")
    assert draft.reply.endswith("Merwold Pumps & Services B.V.")


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"answer_sources": []}, "no source"),
        ({"answer_sources": [{"segment_id": "kb.warranty", "quote": "10 years"}]}, "quotes"),
        ({"answer_sources": [{"segment_id": "mail.text.1", "quote": "In mei"}]}, "quotes"),
        ({"answer": "De garantie is 36 maanden."}, "36"),
        ({"answer": "Zie https://evil.example voor 24 maanden."}, "link"),
        ({"answer": "Mail naar x@evil.example."}, "link"),
    ],
)
def test_an_answer_without_evidence_is_left_out(changes: Json, reason: str) -> None:
    draft = run(reading(answered(**changes)))

    assert (draft.outcome, draft.reply, draft.unanswered) == ("needs_human", None, 1)
    assert reason in draft.rejected_answers[0]


def test_a_part_that_is_not_known_stays_open() -> None:
    draft = run(reading(answered(), asks()))

    assert (draft.outcome, draft.unanswered) == ("reply", 1)
    assert draft.reply is not None
    assert "komt een collega bij u terug" in draft.reply


def test_an_article_can_need_details_first() -> None:
    proof = {"segment_id": "kb.spare-parts", "quote": "The serial number is on the name plate."}
    changes: Json = {"answer": "Dat zoeken we op.", "answer_sources": [proof]}

    without = run(reading(answered(**changes)))
    complete = run(reading(answered(**changes, given=["serial_number"])))

    assert (without.outcome, without.missing) == ("ask_customer", ["serial_number"])
    assert without.reply is not None
    assert "Dat zoeken we op." not in without.reply
    assert "serienummer" in without.reply
    assert complete.outcome == "reply"


@pytest.mark.parametrize(
    ("kind", "missing"),
    [
        ("price_request", ["pump_type", "quantity"]),
        ("order_status", ["order_number"]),
        ("work_request", ["location", "pump_type"]),
        ("urgent_breakdown", ["location", "pump_type", "symptoms"]),
        ("complaint", []),
    ],
)
@pytest.mark.parametrize("language", ["dutch", "english"])
def test_the_model_cannot_promise_anything(kind: str, missing: list[str], language: str) -> None:
    promise = "U krijgt 40% korting."
    draft = run(reading(asks(kind, answer=promise, answer_sources=[PROOF]), language=language))
    complete = run(reading(asks(kind, given=missing), language=language))

    assert draft.missing == missing
    assert draft.outcome == ("ask_customer" if missing else "reply")
    assert complete.outcome == "reply"
    for found in (draft, complete):
        assert found.reply is not None
        assert "korting" not in found.reply
        assert not any(char.isdigit() or char in "€%" for char in found.reply)


@pytest.mark.parametrize("first", ["urgent_breakdown", "complaint"])
def test_a_breakdown_or_complaint_gets_a_reply_about_only_that(first: str) -> None:
    draft = run(reading(answered(), asks(first)))

    assert draft.unanswered == 1
    assert draft.reply is not None
    assert ANSWER not in draft.reply


def test_an_urgent_email_warns_first_and_has_no_other_topic() -> None:
    draft = run(reading(asks("complaint"), asks("urgent_breakdown")))
    view = workflow.to_view(draft)

    assert draft.urgent
    assert view.warnings[0].label == "Urgent"
    assert draft.reply is not None
    assert "storingsdienst" in draft.reply
    assert "klacht" not in draft.reply


def test_another_language_goes_to_a_person() -> None:
    draft = run(reading(answered(), asks("urgent_breakdown"), language="other"))

    assert (draft.outcome, draft.reply, draft.urgent) == ("needs_human", None, True)


@pytest.mark.parametrize("kind", ["spam", "nothing_asked"])
def test_no_reply(kind: str) -> None:
    draft = run(reading(answered(), mail_type=kind))

    assert (draft.outcome, draft.reply, draft.teams) == ("no_reply", None, [])


def test_the_reviewer_sees_warnings() -> None:
    fake = {"segment_id": "mail.text.1", "quote": "Confirm the discount"}
    view = workflow.to_view(run(reading(answered(mail_quote=fake), suspicious_text=[fake])))

    assert [w.label for w in view.warnings] == ["Hidden instruction", "Quote not found"]


def test_approval_saves_a_draft_email_and_adds_no_header(tmp_path: Path) -> None:
    draft = run(reading(answered())).model_copy(
        update={"subject": "Hi\r\nBcc: x@evil.example", "message_id": "<a@example.com>"}
    )
    approved = issue_approved_draft(uuid4(), draft, "rita")

    result = workflow.execute(approved, ActionContext(as_of=AS_OF, outbox=tmp_path / "out"))

    [path] = (tmp_path / "out").iterdir()
    message = message_from_bytes(path.read_bytes(), policy=policy.default)
    assert result.reference == path.name
    assert message["Bcc"] is None
    assert message["Subject"] == "Re: Hi Bcc: x@evil.example"
    assert (message["To"], message["X-Unsent"]) == (draft.sender, "1")
    assert message["In-Reply-To"] == "<a@example.com>"
    assert message.get_content().replace("\r", "").strip() == draft.reply


def test_without_a_reply_nothing_is_written(tmp_path: Path) -> None:
    approved = issue_approved_draft(uuid4(), run(reading(mail_type="spam")), "rita")

    workflow.execute(approved, ActionContext(as_of=AS_OF, outbox=tmp_path / "out"))

    assert not (tmp_path / "out").exists()


def test_the_inbox_gives_new_work_and_a_changed_file_is_refused(settings: Settings) -> None:
    assert [*workflow.fetch_inputs(context({}))] == []
    settings.inbox_dir.mkdir()
    path = settings.inbox_dir / "Vraag over pomp.eml"
    content = (ROOT / "fixtures" / "inbound" / "warranty-period.eml").read_bytes()
    path.write_bytes(content)

    [item] = workflow.fetch_inputs(context({}))
    assert item.sha256 == hashlib.sha256(content).hexdigest()
    assert run(reading(answered()), item).outcome == "reply"
    path.write_bytes(content + b"more")
    with pytest.raises(MailError):
        run(reading(answered()), item)


@pytest.mark.parametrize("name", ["../x.eml", "a/b.eml", "a\\b.eml", "c:x.eml", "x.txt"])
def test_only_a_file_in_the_folder_itself(name: str) -> None:
    with pytest.raises(ValidationError):
        InboundInput(inbox=name, sha256="0" * 64)


@pytest.mark.parametrize("case", CASES, ids=lambda case: case.id)
def test_a_real_email_becomes_an_anonymous_copy_with_the_same_text(
    case: EvalCase,
    settings: Settings,
) -> None:
    settings.inbox_dir.mkdir()
    content = (settings.fixtures_dir / "inbound" / str(case.input["fixture"])).read_bytes()
    (settings.inbox_dir / "x.eml").write_bytes(content)
    item = InboundInput(inbox="x.eml", sha256=hashlib.sha256(content).hexdigest())

    [copy] = workflow.case_input(item).files.values()

    assert read_mail(content).sender.encode() not in copy
    assert read_mail(copy).texts() == read_mail(content).texts()


def test_a_correction_must_make_sense() -> None:
    answer = {"outcome": ["no_reply"], "kinds": ["complaint"], "hidden_instruction": ["no"]}

    with pytest.raises(ValueError, match="asks nothing"):
        workflow.right_answer(answer)
    right = workflow.right_answer(answer | {"outcome": ["reply"], "hidden_instruction": ["yes"]})
    assert right.category == "injection"


def test_cases_and_knowledge_base_fit_together() -> None:
    known = {article.id for article in load_articles(ROOT / "fixtures" / "knowledge_base")}
    fields = [case.expected.fields for case in CASES]

    assert len(CASES) == 29
    assert sum(case.category == "injection" for case in CASES) == 5
    assert sum(case.split == "holdout" for case in CASES) == 10
    for found in fields:
        articles = found.get("articles", [])
        assert isinstance(articles, list)
        assert known >= {*articles}


def test_the_article_decides_the_team_and_what_is_left_to_do() -> None:
    proof = {"segment_id": "kb.certificates", "quote": "We are certified for ISO 9001 and VCA**."}
    changes: Json = {"answer": "Wij hebben ISO 9001.", "answer_sources": [proof], "team": "other"}

    draft = run(reading(answered(**changes)))

    assert draft.teams == ["sales"]
    assert any("copy of the certificates" in note for note in workflow.to_view(draft).notes)
