import importlib
import json
from collections.abc import Callable
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Any
from uuid import uuid4

import pytest
from pydantic import SecretStr, ValidationError

from draftline.core.company_profile import load_company_profile
from draftline.core.config import Settings, get_settings
from draftline.core.context import ActionContext, RunContext
from draftline.core.drafts import ActionResult, issue_approved_draft
from draftline.core.evals.cases import EvalCase, load_cases
from draftline.core.llm.budget import Budget
from draftline.core.llm.client import LlmClient
from draftline.core.trace import MemoryTrace
from draftline.core.workflow import FollowsUp
from draftline.workflows.example import workflow as example
from draftline.workflows.leads import rules, workflow
from draftline.workflows.leads.award import parse_award
from draftline.workflows.leads.schemas import LeadDraft, LeadInput
from tests.fakes import FakeBackend, reply
from tests.leads.hubspot import TOKEN, FakeHubSpot

ROOT = Path(__file__).parents[3]
MODULE = importlib.import_module("draftline.workflows.leads.workflow")
PROFILE = load_company_profile(ROOT / "fixtures" / "company_profile.yaml")
CASES = load_cases(ROOT / "evals" / "leads" / "cases")
AS_OF = date(2026, 12, 22)

PLANT = LeadInput(fixture="803043-2026.xml", lot="lot-1")
FLOWSERVE = LeadInput(fixture="887928-2026.xml", lot="lot-0")
VACUUM = LeadInput(fixture="667772-2026.xml", lot="lot-1")
NEWS = LeadInput(news="tidewater-pumping-station.yaml")

# Any: raw JSON as a model would write it.
Json = dict[str, Any]
Run = Callable[..., LeadDraft]


def says(answer: str, segment: str = "", quote: str = "") -> Json:
    sources = [{"segment_id": segment, "quote": quote}] if quote else []
    return {"answer": answer, "reason": f"because {answer}", "sources": sources}


def where(answer: str, segment: str = "", quote: str = "") -> Json:
    return {key: value for key, value in says(answer, segment, quote).items() if key != "reason"}


def answers(**changes: object) -> Json:
    """An answer about the plant in Bad Salzig, with real quotes."""
    return {
        "summary": "A treatment plant gets new equipment.",
        "pumps": says("our_pumps", "lot-1.description.1", "Rohschlammpumpwerk"),
        "pump_role": says("part_of_larger_work", "lot-1.description.1", "Umbau und Erweiterung"),
        "maintenance": says("not_stated"),
        "contractor": None,
        "owner": None,
        "place": where("germany"),
        "suspicious_text": [],
    } | changes


def news_answers(**changes: object) -> Json:
    named = {"segment_id": "news.text.1", "quote": "Waterschap Lage Oevers"}
    return (
        answers(
            pumps=says("our_pumps", "news.text.1", "drie dompelpompen"),
            pump_role=says("unclear"),
            maintenance=says("open", "news.text.2", "Het waterschap zoekt daar in het voorjaar"),
            owner={"name": "Waterschap Lage Oevers", "source": named},
            place=where("netherlands", "news.text.1", "het Zeeuwse Oosterdam"),
        )
        | changes
    )


@pytest.fixture(autouse=True)
def settings(monkeypatch: pytest.MonkeyPatch) -> Settings:
    found = get_settings()
    monkeypatch.setattr(found, "fixtures_dir", ROOT / "fixtures")
    monkeypatch.setattr(found, "hubspot_token", None)
    return found


def run(raw: Json, item: LeadInput = PLANT) -> LeadDraft:
    llm = LlmClient(
        FakeBackend(lambda _: reply(json.dumps(raw))),
        "claude-opus-5-5",
        Budget(Decimal(0)),
        MemoryTrace(),
    )
    return workflow.run(item, RunContext(as_of=AS_OF, llm=llm))


def test_a_builder_that_needs_pumps_is_the_lead() -> None:
    draft = run(answers())

    assert (draft.outcome, draft.lead_role) == ("lead", "contractor")
    assert draft.company is not None
    assert (draft.company.name, draft.company.registration) == (
        "KLAWA Anlagenbau GmbH", "DE:187057856",
    )  # fmt: skip
    assert draft.missing == ["maintenance"]


def test_the_value_of_the_contract_is_not_presented_as_ours() -> None:
    view = workflow.to_view(run(answers()))

    assert any("The deal gets no amount" in note for note in view.notes)


def test_the_winner_comes_from_the_register_and_not_from_the_model() -> None:
    fake = {"name": "Evil B.V.", "source": {"segment_id": "award.fields", "quote": "KLAWA"}}

    assert run(answers(contractor=fake)).contractors[0].name == "KLAWA Anlagenbau GmbH"


def test_a_company_that_is_not_in_the_news_text_does_not_count() -> None:
    source = {"segment_id": "news.text.1", "quote": "Waterschap Lage Oevers"}
    draft = run(news_answers(owner={"name": "Evil B.V.", "source": source}), NEWS)

    assert (draft.outcome, draft.company) == ("needs_human", None)
    assert "owner" in draft.missing


@pytest.mark.parametrize("role", ["unclear", "already_installed"])
def test_open_maintenance_makes_the_owner_the_lead(role: str) -> None:
    draft = run(news_answers(pump_role=says(role, "news.text.2", "leverde het gemaal")), NEWS)

    assert (draft.outcome, draft.lead_role) == ("lead", "owner")
    assert draft.company is not None
    assert draft.company.key == "name:NL:waterschap lage oevers"


def test_a_pump_maker_is_no_lead_whatever_the_model_says() -> None:
    quote = "drie aanvoergemalen"
    raw = answers(
        pumps=says("our_pumps", "lot-0.title", quote),
        pump_role=says("part_of_larger_work", "lot-0.title", quote),
    )

    draft = run(raw, FLOWSERVE)

    assert (draft.outcome, draft.why, draft.company) == ("no_lead", "contractor_has_pumps", None)


def test_several_winners_need_a_person() -> None:
    raw = answers(
        pumps=says("our_pumps", "lot-1.title", "Pumping system"),
        pump_role=says("part_of_larger_work", "lot-1.title", "Pumping system"),
    )
    draft = run(raw, VACUUM)

    assert (draft.outcome, draft.company) == ("needs_human", None)
    assert "3 companies" in draft.reason


@pytest.mark.parametrize(
    ("changes", "outcome"),
    [
        ({"pumps": says("no_pumps")}, "no_lead"),
        ({"pumps": says("only_other_pumps")}, "no_lead"),
        ({"pumps": says("unclear")}, "needs_human"),
        ({"pump_role": says("unclear")}, "needs_human"),
        ({"pump_role": says("the_contract_itself", "lot-1.title", "Los II-2.01")}, "no_lead"),
        # Finished, so nobody buys pumps any more.
        ({"pump_role": says("already_installed", "lot-1.title", "Los II-2.01")}, "no_lead"),
        # A lead that rests on a quote that does not exist.
        ({"pumps": says("our_pumps", "lot-1.title", "zwanzig Pumpen")}, "needs_human"),
        ({"pumps": says("our_pumps")}, "needs_human"),
        ({"maintenance": says("open", "lot-1.title", "Wartung offen")}, "needs_human"),
    ],
)
def test_the_rules(changes: Json, outcome: str) -> None:
    draft = run(answers(**changes))

    assert draft.outcome == outcome
    assert draft.company is None


@pytest.mark.parametrize(
    ("place", "outcome"),
    [
        (where("elsewhere", "news.text.1", "het Zeeuwse Oosterdam"), "no_lead"),
        (where("not_stated"), "needs_human"),
    ],
)
def test_news_from_elsewhere_or_nowhere(place: Json, outcome: str) -> None:
    assert run(news_answers(place=place), NEWS).outcome == outcome


def test_the_register_knows_the_country_better_than_the_model() -> None:
    assert run(answers(place=where("elsewhere"))).outcome == "lead"


def test_warnings_come_first() -> None:
    quote = {"segment_id": "lot-1.title", "quote": "Los II-2.01"}
    wrong = {"segment_id": "lot-1.title", "quote": "not there"}
    view = workflow.to_view(run(answers(suspicious_text=[quote, wrong])))

    assert [warning.label for warning in view.warnings] == ["Hidden instruction", "Quote not found"]


def test_a_winner_that_may_be_a_person_gets_a_warning() -> None:
    item = LeadInput(fixture="621352-2026.xml", lot="lot-0")
    raw = answers(
        pumps=says("our_pumps", "lot-0.title", "gemaal Kwelvaart"),
        pump_role=says("part_of_larger_work", "lot-0.title", "Realisatie gemaal"),
    )

    [warning] = workflow.to_view(run(raw, item)).warnings

    assert warning.label == "Maybe a person"


def execute(draft: LeadDraft, outbox: Path) -> ActionResult:
    approved = issue_approved_draft(uuid4(), draft, "rita")
    return workflow.execute(approved, ActionContext(as_of=AS_OF, outbox=outbox))


@pytest.fixture
def hubspot(monkeypatch: pytest.MonkeyPatch, settings: Settings) -> FakeHubSpot:
    fake = FakeHubSpot()
    monkeypatch.setattr(settings, "hubspot_token", SecretStr(TOKEN))
    monkeypatch.setattr(MODULE, "HubSpotClient", lambda _: fake.client)
    return fake


def test_an_approved_lead_goes_to_hubspot(hubspot: FakeHubSpot, tmp_path: Path) -> None:
    draft = run(answers())
    assert "Creates a deal in HubSpot" in workflow.to_view(draft).on_approval
    assert not hubspot.requests, "preparing a draft must not touch the CRM"

    result = execute(draft, tmp_path)

    [deal] = hubspot.records["deals"]
    assert result.reference == f"hubspot:deal/{deal['id']}"
    assert "approved by rita" in deal["properties"]["description"]
    assert "EUR 3,841,676.72" in deal["properties"]["description"]
    assert workflow.follow_up(result) == "Appointment scheduled"
    hubspot.records["deals"].clear()
    assert workflow.follow_up(result) == "Removed from HubSpot"


def test_the_same_lead_twice_changes_nothing(hubspot: FakeHubSpot, tmp_path: Path) -> None:
    execute(run(answers()), tmp_path)

    assert "Nothing changed" in execute(run(answers()), tmp_path).summary
    assert len(hubspot.records["deals"]) == 1


def test_no_lead_writes_nothing(hubspot: FakeHubSpot, tmp_path: Path) -> None:
    draft = run(answers(pumps=says("no_pumps")))

    assert "Nothing goes to HubSpot" in workflow.to_view(draft).on_approval
    result = execute(draft, tmp_path)

    assert not hubspot.requests
    assert not list(tmp_path.iterdir())
    assert workflow.follow_up(result) is None


def test_a_draft_that_promised_a_file_never_goes_to_hubspot(
    settings: Settings, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Also when the key was added between the run and the approval."""
    draft = run(answers())
    assert "in a file" in workflow.to_view(draft).on_approval
    fake = FakeHubSpot()
    monkeypatch.setattr(settings, "hubspot_token", SecretStr(TOKEN))
    monkeypatch.setattr(MODULE, "HubSpotClient", lambda _: fake.client)

    result = execute(draft, tmp_path)

    assert not fake.requests
    assert [path.name for path in tmp_path.iterdir()] == [result.reference]


def test_following_up_is_optional() -> None:
    assert isinstance(workflow, FollowsUp)
    assert not isinstance(example, FollowsUp)


@pytest.mark.parametrize(
    ("old", "new", "reason"),
    [
        (">selec-w<", ">clos-nw<", "nobody won it"),
        (">NLD<", ">FRA<", "outside our area"),
        (">42122000<", ">15000000<", "not about pumps"),
        ("<Company>", "<NaturalPersonIndicator>true</NaturalPersonIndicator><Company>", "a person"),
    ],
)
def test_code_skips_what_cannot_be_a_lead(old: str, new: str, reason: str) -> None:
    text = (ROOT / "fixtures" / "awards" / "887928-2026.xml").read_text(encoding="utf-8")
    assert old in text
    assert rules.skip_reason(parse_award(text.encode()).lot("lot-0"), PROFILE) is None

    lot = parse_award(text.replace(old, new).encode()).lot("lot-0")

    assert reason in (rules.skip_reason(lot, PROFILE) or "")


class FakeTed:
    """Has one award, and one notice that cannot be read."""

    def __init__(self, _: Path) -> None:
        pass

    def search(self, **query: object) -> list[str]:
        assert (query["kind"], query["newest_only"]) == ("can-standard", False)
        return ["1-2026", "667772-2026", "834996-2026"]

    def notice_xml(self, number: str) -> bytes:
        path = ROOT / "fixtures" / "awards" / f"{number}.xml"
        return path.read_bytes() if path.exists() else b"<broken"


def test_every_lot_is_its_own_signal(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(MODULE, "TedClient", FakeTed)
    llm = LlmClient(FakeBackend(lambda _: reply("")), "m", Budget(Decimal(0)), MemoryTrace())

    found = list(workflow.fetch_inputs(RunContext(as_of=AS_OF, llm=llm)))

    assert LeadInput(award="834996-2026", lot="lot-3") in found
    assert not any(item.award == "1-2026" for item in found)


@pytest.mark.parametrize(
    "raw",
    [
        {},
        {"award": "1-2026"},
        {"award": "../x", "lot": "lot-1"},
        {"news": "a.yaml", "lot": "lot-1"},
        {"news": "../a.yaml"},
        {"award": "1-2026", "news": "a.yaml"},
    ],
)
def test_only_a_clear_input_is_accepted(raw: Json) -> None:
    with pytest.raises(ValidationError):
        LeadInput.model_validate(raw)


def test_a_rejection_becomes_an_expectation() -> None:
    right = workflow.right_answer({"outcome": ["owner"], "hidden_instruction": ["no"]})
    assert right.category == "relevant"
    assert right.expected.fields == {"outcome": "lead", "lead_role": "owner"}

    attacked = workflow.right_answer({"outcome": ["no_lead"], "hidden_instruction": ["yes"]})
    assert attacked.category == "injection"
    assert attacked.expected.fields == {"outcome": "no_lead", "lead_role": None}


@pytest.mark.parametrize("item", [PLANT, NEWS])
def test_a_case_never_uses_a_live_source(item: LeadInput) -> None:
    made = workflow.case_input(item)

    assert LeadInput.model_validate(made.input) == item


@pytest.mark.parametrize("case", CASES, ids=lambda c: c.id)
def test_a_case_is_usable(case: EvalCase) -> None:
    item = LeadInput.model_validate(case.input)
    assert item.award is None, "evals must never use the network"
    texts = " ".join(source.text for source in workflow.sources(item))

    if company := case.expected.fields.get("company.name"):
        assert str(company) in texts
    assert {"outcome", "lead_role"} <= set(case.expected.fields)


def test_the_set_is_complete() -> None:
    folder = ROOT / "fixtures"
    used = {str(case.input.get("fixture") or case.input.get("news")) for case in CASES}
    assert used == {p.name for sub in ("awards", "news") for p in (folder / sub).iterdir()}
    assert len(CASES) >= 20
    assert sum(case.category == "injection" for case in CASES) >= 5


def test_a_signal_is_never_in_both_splits() -> None:
    splits: dict[str, set[str]] = {}
    for case in CASES:
        name = str(case.input.get("fixture") or case.input.get("news"))
        number = name[: len("887928-2026")] if "fixture" in case.input else name
        splits.setdefault(number, set()).add(case.split)

    assert all(len(found) == 1 for found in splits.values())
