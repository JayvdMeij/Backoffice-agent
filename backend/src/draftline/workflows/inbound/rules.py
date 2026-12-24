"""Decide what the reply does with every question. Plain code, see ADR 0017."""

import re
from collections.abc import Mapping, Sequence
from typing import NamedTuple

from draftline.core.drafts import SourceRef
from draftline.core.evidence import locate_all
from draftline.workflows.inbound.schemas import (
    Article,
    Detail,
    Handled,
    Kind,
    Outcome,
    Question,
    Reading,
    Team,
)

# What a colleague needs before they can start.
NEEDED: dict[Kind, tuple[Detail, ...]] = {
    "urgent_breakdown": ("location", "pump_type", "symptoms"),
    "price_request": ("pump_type", "quantity"),
    "order_status": ("order_number",),
    "work_request": ("location", "pump_type"),
}
TEAM: dict[Kind, Team] = {
    "complaint": "support",
    "order_status": "sales",
    "price_request": "sales",
    "urgent_breakdown": "support",
    "work_request": "support",
}
_NUMBER = re.compile(r"\d+(?:[.,:]\d+)*")
_LINK_OR_ADDRESS = re.compile(r"https?:|www\.|\S@\S|\b[\w-]+\.(?:com|nl|be|de|eu|net|org)\b", re.I)


class Verdict(NamedTuple):
    """The proposal, before it becomes a draft."""

    outcome: Outcome
    teams: list[Team]
    urgent: bool
    handled: list[Handled]
    answers: list[str]
    """Checked answers from the knowledge base, in the order of the questions."""
    articles: list[str]
    rejected: list[str]


def decide(reading: Reading, articles: Sequence[Article]) -> Verdict:
    """Apply the rules to what the agent read."""
    if reading.mail_type != "customer":
        return Verdict("no_reply", [], False, [], [], [], [])
    # An urgent breakdown or a complaint gets a reply about only that.
    kinds = {question.kind for question in reading.questions}
    first = next((kind for kind in ("urgent_breakdown", "complaint") if kind in kinds), None)
    known = {article.id: article for article in articles}
    handled: list[Handled] = []
    answers: list[str] = []
    used: set[str] = set()
    teams: set[Team] = set()
    rejected: list[str] = []
    for question in reading.questions:
        cited: set[str] = set()
        if reading.language == "other":
            handled.append(_open(question, "We only answer in Dutch and English."))
        elif first and question.kind != first:
            handled.append(_open(question, f"The {first.replace('_', ' ')} comes first."))
        elif question.kind == "other":
            handled.append(_open(question, "A colleague has to look at this."))
        elif question.kind == "information":
            item, cited, problem = _information(question, known)
            handled.append(item)
            used |= cited
            if problem:
                rejected.append(problem)
            if item.status == "answered" and question.answer:
                answers.append(question.answer.strip())
        else:
            handled.append(_work_for_a_colleague(question))
        # An article knows better than the model who handles this.
        teams |= {known[name].team for name in cited} or {TEAM.get(question.kind, question.team)}
    statuses = {item.status for item in handled}
    outcome: Outcome
    if "asks_details" in statuses:
        outcome = "ask_customer"
    elif statuses & {"answered", "acknowledged"}:
        outcome = "reply"
    else:
        outcome = "needs_human"
    urgent = "urgent_breakdown" in kinds
    return Verdict(outcome, sorted(teams), urgent, handled, answers, sorted(used), rejected)


def refusal(answer: str, sources: Sequence[SourceRef], known: Mapping[str, Article]) -> str | None:
    """Return why an answer cannot be used, or None when its evidence is real."""
    if not sources:
        return "it has no source"
    texts = {f"kb.{article.id}": article.text for article in known.values()}
    found = locate_all(sources, texts)
    if found is None:
        return "it quotes something that is not in the knowledge base"
    cited = " ".join(texts[ref.segment_id] for ref in found)
    strange = set(_NUMBER.findall(answer)) - set(_NUMBER.findall(cited))
    if strange:
        return f"it mentions {', '.join(sorted(strange))}, which is not in the article it quotes"
    if _LINK_OR_ADDRESS.search(answer):
        return "it contains a link or an address"
    return None


def _information(
    question: Question, known: Mapping[str, Article]
) -> tuple[Handled, set[str], str | None]:
    if not question.answer or not question.answer.strip():
        return _open(question, "The knowledge base does not answer this."), set(), None
    if reason := refusal(question.answer, question.answer_sources, known):
        problem = f"{question.question}: {reason}"
        return _open(question, f"The answer was refused: {reason}."), set(), problem
    texts = {f"kb.{article.id}": article.text for article in known.values()}
    refs = locate_all(question.answer_sources, texts) or []
    cited = {ref.segment_id.removeprefix("kb.") for ref in refs}
    missing = _missing([need for name in sorted(cited) for need in known[name].needs], question)
    handled = Handled(
        kind=question.kind,
        question=question.question,
        status="asks_details" if missing else "answered",
        why="We need more details first." if missing else question.answer.strip(),
        missing=missing,
        sources=[question.mail_quote, *refs],
    )
    return handled, cited, None


def _work_for_a_colleague(question: Question) -> Handled:
    missing = _missing(NEEDED.get(question.kind, ()), question)
    return Handled(
        kind=question.kind,
        question=question.question,
        status="asks_details" if missing else "acknowledged",
        why="A colleague has to do this. The reply only says that we received it"
        + (", and asks what is missing." if missing else "."),
        missing=missing,
        sources=[question.mail_quote],
    )


def _missing(needed: Sequence[Detail], question: Question) -> list[Detail]:
    return sorted(set(needed) - set(question.given))


def _open(question: Question, why: str) -> Handled:
    return Handled(
        kind=question.kind,
        question=question.question,
        status="open",
        why=why,
        missing=[],
        sources=[question.mail_quote],
    )
