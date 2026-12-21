"""Decide with plain code. The rules are explained in docs/design.md and ADR 0009.

Code reads the fixed fields. The agent only judges what is written in running text.
"""

from collections.abc import Sequence
from datetime import date
from typing import Literal

from draftline.core.company_profile import CompanyProfile, HardRules, IfNotStated
from draftline.workflows.tenders.notice import Lot, Notice
from draftline.workflows.tenders.schemas import (
    Assessment,
    Contradiction,
    Criterion,
    Decision,
    Finding,
    LotAssessment,
    LotResult,
    Status,
)

_CORE_WORK: dict[str, Status] = {
    "our_pumps": "met",
    "partly_our_pumps": "unclear",
    "only_other_pumps": "not_met",
    "not_about_pumps": "not_met",
    "unclear": "unclear",
}
_EXCLUDED_WORK: dict[str, Status] = {
    "none": "met",
    "partly": "unclear",
    "entirely": "not_met",
    "unclear": "unclear",
}
_CREDENTIALS: dict[str, Status] = {
    "none_required": "not_stated",
    "held": "met",
    "not_held": "not_met",
    "alternative_accepted": "unclear",
    "unclear": "unclear",
}
_CONTRADICTED: dict[str, Criterion] = {
    "deadline": "preparation",
    "value": "value_eur",
    "country": "countries",
}


def check_fields(notice: Notice, lot: Lot, profile: CompanyProfile, as_of: date) -> list[Finding]:
    """Judge what the fixed fields of the notice can tell."""
    rules = profile.decision_rules.hard
    findings = [
        _countries(lot, rules),
        _preparation(lot, rules, as_of),
        _value(notice, lot, rules),
    ]
    return findings + _cpv(notice, lot, rules)


def _countries(lot: Lot, rules: HardRules) -> Finding:
    allowed = set(rules.countries.allowed)
    found = set(lot.countries)
    listed = ", ".join(lot.countries)
    if not found:
        return _finding("countries", "not_stated", "The notice does not say where the work is.")
    if found <= allowed:
        return _finding("countries", "met", f"The work is in {listed}.")
    if found & allowed or any(code.startswith("anyw") for code in found):
        return _finding("countries", "unclear", f"The work is partly outside our area: {listed}.")
    return _finding("countries", "not_met", f"The work is outside our area: {listed}.")


def _preparation(lot: Lot, rules: HardRules, as_of: date) -> Finding:
    if lot.deadline is None:
        return _finding("preparation", "not_stated", "The notice gives no deadline.")
    days = (lot.deadline - as_of).days
    minimum = rules.preparation.min_calendar_days
    status: Status = "met" if days >= minimum else "not_met"
    return _finding(
        "preparation",
        status,
        f"{days} calendar days until {lot.deadline.isoformat()}; we need {minimum}.",
    )


def _value(notice: Notice, lot: Lot, rules: HardRules) -> Finding:
    low, high = rules.value_eur.min, rules.value_eur.max
    value = lot.value or notice.value
    only_total = lot.value is None and len(notice.lots) > 1
    if value is None:
        return _finding("value_eur", "not_stated", "The notice gives no value.")
    amount = f"{value.currency} {value.amount:,.0f}"
    if value.currency != "EUR":
        return _finding("value_eur", "unclear", f"The value is not in euros: {amount}.")
    if value.amount < low:
        return _finding("value_eur", "not_met", f"{amount} is below our minimum of EUR {low:,}.")
    if value.amount > high:
        if only_total:
            reason = f"{amount} for all lots together is above EUR {high:,}; one lot may still fit."
            return _finding("value_eur", "unclear", reason)
        return _finding("value_eur", "not_met", f"{amount} is above our maximum of EUR {high:,}.")
    return _finding("value_eur", "met", f"{amount}{' for all lots together' * only_total}.")


def _cpv(notice: Notice, lot: Lot, rules: HardRules) -> list[Finding]:
    """Reject only when the CPV codes leave no doubt. Otherwise the agent reads the text."""
    codes = {*lot.cpv, *notice.cpv}
    core = rules.core_work.cpv_prefixes
    excluded = rules.excluded_work.cpv_prefixes
    if not codes:
        return []
    listed = ", ".join(sorted(codes))
    related = {code for code in codes if any(_related(code, prefix) for prefix in core)}
    if not related:
        return [_finding("core_work", "not_met", f"No CPV code for pumps: {listed}.")]
    if all(any(code.startswith(prefix) for prefix in excluded) for code in related):
        return [_finding("excluded_work", "not_met", f"CPV code for work we do not do: {listed}.")]
    return []


def _related(code: str, prefix: str) -> bool:
    """A more specific code is related, and so is a broader one, such as 42000000."""
    return code.startswith(prefix) or prefix.startswith(code.rstrip("0"))


def certain_rejection(findings: Sequence[Finding]) -> bool:
    """Tell whether the fields alone are enough for a no_go."""
    return any(finding.status == "not_met" for finding in findings)


def combine(
    fields: Sequence[Finding],
    assessment: LotAssessment | None,
    contradictions: Sequence[Contradiction],
) -> list[Finding]:
    """Put the findings of code and agent together, one per criterion."""
    doubted = {_CONTRADICTED[item.field]: item for item in contradictions}
    findings = {finding.criterion: finding for finding in fields}
    for criterion, item in doubted.items():
        findings[criterion] = Finding(
            criterion=criterion,
            status="unclear",
            reason=f"The text contradicts the field: {item.explanation}",
            sources=[item.source],
        )
    if assessment is None:
        for missing in ("core_work", "excluded_work", "credentials"):
            findings.setdefault(
                missing, _finding(missing, "unclear", "The agent skipped this lot.")
            )
    else:
        core, excluded, papers = (
            assessment.core_work,
            assessment.excluded_work,
            assessment.credentials,
        )
        findings["core_work"] = Finding(
            criterion="core_work",
            status=_CORE_WORK[core.answer],
            reason=core.reason,
            sources=core.sources,
        )
        findings["excluded_work"] = Finding(
            criterion="excluded_work",
            status=_EXCLUDED_WORK[excluded.answer],
            reason=excluded.reason,
            sources=excluded.sources,
        )
        findings["credentials"] = Finding(
            criterion="credentials",
            status=_CREDENTIALS[papers.answer],
            reason=papers.reason,
            sources=papers.sources,
        )
    return sorted(findings.values(), key=lambda finding: finding.criterion)


def decide(findings: Sequence[Finding], profile: CompanyProfile) -> Decision:
    """Turn the findings for one lot into a decision. no_go wins from needs_human."""
    if any(finding.status == "not_met" for finding in findings):
        return "no_go"
    if any(needs_person(finding, profile) for finding in findings):
        return "needs_human"
    return "go"


def needs_person(finding: Finding, profile: CompanyProfile) -> bool:
    """Tell whether a finding is open: unclear, or missing where that matters."""
    if finding.status == "unclear":
        return True
    return finding.status == "not_stated" and _if_not_stated(finding, profile) == "needs_human"


def _if_not_stated(finding: Finding, profile: CompanyProfile) -> IfNotStated:
    rule: IfNotStated = getattr(profile.decision_rules.hard, finding.criterion).if_not_stated
    return rule


def decide_tender(lots: Sequence[LotResult]) -> Decision:
    """One lot with go is enough. Otherwise needs_human wins from no_go."""
    decisions = {lot.decision for lot in lots}
    for decision in ("go", "needs_human"):
        if decision in decisions:
            return decision
    return "no_go"


def relevance(assessment: Assessment) -> Literal["relevant", "not_relevant", "uncertain"]:
    """Say whether the work itself fits, apart from papers, time and money."""
    statuses = [
        {_CORE_WORK[lot.core_work.answer], _EXCLUDED_WORK[lot.excluded_work.answer]}
        for lot in assessment.lots
    ]
    if any(status == {"met"} for status in statuses):
        return "relevant"
    if not statuses or any("not_met" not in status for status in statuses):
        return "uncertain"
    return "not_relevant"


def notes(
    notice: Notice, profile: CompanyProfile, as_of: date, lots: Sequence[LotResult]
) -> list[str]:
    """Points of attention. They never change the decision."""
    soft = profile.decision_rules.soft
    result = []
    deadlines = [lot.deadline for lot in notice.lots if lot.deadline]
    minimum = profile.decision_rules.hard.preparation.min_calendar_days
    if deadlines and minimum <= (min(deadlines) - as_of).days <= soft.tight_preparation_days:
        result.append("Little time to prepare.")
    if any(
        f.criterion == "value_eur" and f.status == "not_stated" for x in lots for f in x.findings
    ):
        result.append("The value is missing.")
    if any(
        f.criterion == "credentials" and f.status == "not_stated" for x in lots for f in x.findings
    ):
        result.append("The notice demands no certificate. Check the tender documents.")
    spoken = {
        {"NLD": "nl", "ENG": "en", "DEU": "de"}.get(c, c) for x in notice.lots for c in x.languages
    }
    if spoken and not spoken & set(soft.languages):
        result.append(f"The tender must be written in {', '.join(sorted(spoken))}.")
    return result


def _finding(criterion: Criterion, status: Status, reason: str) -> Finding:
    return Finding(criterion=criterion, status=status, reason=reason)
