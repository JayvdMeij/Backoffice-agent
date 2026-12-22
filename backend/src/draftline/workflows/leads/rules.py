"""Decide whether a signal is a lead, and with whom. Plain code, see ADR 0009 and ADR 0015."""

from collections.abc import Sequence
from typing import NamedTuple

from draftline.core.company_profile import CompanyProfile
from draftline.workflows.leads.award import AwardedLot
from draftline.workflows.leads.companies import Company, plain_name
from draftline.workflows.leads.schemas import Outcome, Qualification, Role, Why

# Work on pumping stations and treatment plants, next to the pumps in the company profile.
SIGNAL_CPV = (
    "45232152",  # pumping station
    "45232423",  # sewage pumping station
    "45232431",  # wastewater pumping station
    "45252100",  # sewage treatment plant
    "45252110",  # mobile plant
    "45252126",  # drinking water treatment plant
    "45252127",  # wastewater treatment plant
    "45252130",  # sewage plant equipment
    "45252200",  # purification plant equipment
    "45252210",  # water purification plant
)
# They make or sell pumps themselves, so they do not need ours. A name that starts like this
# counts: the text of a notice does not say that the winner is a competitor.
PUMP_COMPANIES = (
    "flowserve", "xylem", "sulzer", "grundfos", "ksb", "wilo", "ebara", "hidrostal", "bosman",
    "nijhuis", "pentair", "netzsch", "seepex", "vogelsang", "industrial pump group",
)  # fmt: skip


class Verdict(NamedTuple):
    """The proposal, before it becomes a draft."""

    outcome: Outcome
    why: Why
    role: Role | None
    company: Company | None
    reason: str


def skip_reason(lot: AwardedLot, profile: CompanyProfile) -> str | None:
    """Return why a lot cannot be a lead, when the fields alone already say so."""
    hard = profile.decision_rules.hard
    if not lot.winners:
        return "nobody won it"
    if any(winner.natural_person for winner in lot.winners):
        return "a winner is a person, not a company"
    if lot.countries and not set(lot.countries) & set(hard.countries.allowed):
        return "it is outside our area"
    wanted = (*hard.core_work.cpv_prefixes, *SIGNAL_CPV)
    never = tuple(hard.excluded_work.cpv_prefixes)
    if not any(code.startswith(wanted) and not code.startswith(never) for code in lot.cpv):
        return "it is not about pumps, pumping stations or water treatment"
    return None


def is_pump_company(company: Company) -> bool:
    """Tell whether a company makes or sells pumps itself."""
    name = f"{plain_name(company.name)} "
    return name.startswith(tuple(f"{known} " for known in PUMP_COMPANIES))


def decide(
    answers: Qualification,
    contractors: Sequence[Company],
    owners: Sequence[Company],
    *,
    proven: bool,
) -> Verdict:
    """Apply the rules. ``proven`` is false when a quote behind an answer does not exist."""
    pumps, role, maintenance = answers.pumps, answers.pump_role, answers.maintenance
    if answers.place.answer == "elsewhere":
        return Verdict("no_lead", "outside_our_area", None, None, "This is outside our area.")
    if not proven:
        reason = "The text does not contain what the agent quoted."
        return Verdict("needs_human", "unclear", None, None, reason)
    if pumps.answer in ("only_other_pumps", "no_pumps"):
        return Verdict("no_lead", "not_our_pumps", None, None, pumps.reason)
    if pumps.answer == "unclear":
        return Verdict("needs_human", "unclear", None, None, pumps.reason)
    if answers.place.answer == "not_stated":
        reason = "The text does not say where this is."
        return Verdict("needs_human", "unclear", None, None, reason)

    makes_pumps = any(is_pump_company(company) for company in contractors)
    if role.answer == "part_of_larger_work" and not makes_pumps:
        return _one("contractor_needs_pumps", "contractor", contractors, role.reason)
    if maintenance.answer == "open":
        return _one("maintenance_is_open", "owner", owners, maintenance.reason)
    if role.answer == "unclear" and not makes_pumps:
        return Verdict("needs_human", "unclear", None, None, role.reason)
    if role.answer == "already_installed" and not makes_pumps:
        return Verdict("no_lead", "already_installed", None, None, role.reason)
    reason = "The contractor makes or sells pumps itself." if makes_pumps else role.reason
    return Verdict("no_lead", "contractor_has_pumps", None, None, reason)


def _one(why: Why, role: Role, companies: Sequence[Company], reason: str) -> Verdict:
    """Propose the company, or ask a person when there is not exactly one."""
    if len(companies) == 1:
        return Verdict("lead", why, role, companies[0], reason)
    count = "no company" if not companies else f"{len(companies)} companies"
    problem = (
        f"{reason} But there is {count} as {role}."
        if not companies
        else (f"{reason} But there are {count} as {role}, so a person has to choose.")
    )
    return Verdict("needs_human", "unclear", None, None, problem)
