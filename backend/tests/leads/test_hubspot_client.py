import httpx2
import pytest

from draftline.workflows.leads.companies import Company
from draftline.workflows.leads.hubspot_client import Created, HubSpotError, NotSureError
from tests.leads.hubspot import TOKEN, FakeHubSpot

KANTERS = Company(name="Kanters B.V.", country="NL", registration="NL:56431236")


@pytest.fixture
def hubspot() -> FakeHubSpot:
    return FakeHubSpot()


def create(hubspot: FakeHubSpot, company: Company = KANTERS, signal: str = "ted/1") -> Created:
    return hubspot.client.create_lead(
        company, signal=signal, deal_name="Kanters: pumps", description="why"
    )


def test_a_new_lead_becomes_a_company_and_a_linked_deal(hubspot: FakeHubSpot) -> None:
    created = create(hubspot)

    [company], [deal] = hubspot.records["companies"], hubspot.records["deals"]
    assert created == Created(deal["id"], company["id"], new_company=True, new_deal=True)
    assert company["properties"] == {"name": "Kanters B.V.", "draftline_company": "NL:56431236"}
    assert deal["properties"]["dealstage"] == "new"
    assert "amount" not in deal["properties"]
    assert hubspot.writes[1]["associations"][0]["to"] == {"id": company["id"]}


def test_the_same_signal_twice_makes_one_deal(hubspot: FakeHubSpot) -> None:
    first, second = create(hubspot), create(hubspot)

    assert (second.deal_id, second.new_deal) == (first.deal_id, False)
    assert len(hubspot.records["companies"]) == len(hubspot.records["deals"]) == 1


def test_two_signals_about_one_company_share_it(hubspot: FakeHubSpot) -> None:
    create(hubspot, signal="ted/1")
    other_name = KANTERS.model_copy(update={"name": "Kanters Pompen B.V."})
    created = create(hubspot, other_name, signal="ted/2")

    assert not created.new_company
    assert (len(hubspot.records["companies"]), len(hubspot.records["deals"])) == (1, 2)


@pytest.mark.parametrize("name", ["KANTERS BV", "Kanters", "kanters  b.v."])
def test_a_company_that_a_colleague_added_is_used_and_not_changed(
    hubspot: FakeHubSpot, name: str
) -> None:
    known = hubspot.add("companies", name=name)

    created = create(hubspot)

    assert (created.company_id, created.new_company) == (known, False)
    assert hubspot.records["companies"] == [{"id": known, "properties": {"name": name}}]


def test_another_company_with_the_same_name_is_not_used(hubspot: FakeHubSpot) -> None:
    hubspot.add("companies", name="Kanters B.V.", draftline_company="NL:11111111")
    hubspot.add("companies", name="Kanters Transport B.V.")

    assert create(hubspot).new_company


def test_nothing_is_written_when_it_could_be_several_companies(hubspot: FakeHubSpot) -> None:
    hubspot.add("companies", name="Kanters BV")
    hubspot.add("companies", name="Kanters")

    with pytest.raises(NotSureError, match="2 companies"):
        create(hubspot)

    assert not hubspot.writes


def test_a_lost_answer_does_not_make_a_second_company(hubspot: FakeHubSpot) -> None:
    hubspot.lose_answer = True

    create(hubspot)

    assert len(hubspot.records["companies"]) == len(hubspot.records["deals"]) == 1


def test_it_waits_longer_when_hubspot_is_busy(hubspot: FakeHubSpot) -> None:
    hubspot.failures = [429, 503, httpx2.ConnectError("down")]

    assert create(hubspot).new_deal
    assert hubspot.pauses == [2, 4, 8]


def test_a_refusal_is_not_repeated_and_shows_no_secrets(hubspot: FakeHubSpot) -> None:
    hubspot.failures = [403]

    with pytest.raises(HubSpotError, match="status 403") as caught:
        create(hubspot)

    assert len(hubspot.requests) == 1
    assert TOKEN not in str(caught.value)
    assert "[email]" in str(caught.value)


def test_a_deal_has_a_stage_until_it_is_gone(hubspot: FakeHubSpot) -> None:
    deal = hubspot.add("deals", dealstage="won")

    assert hubspot.client.deal_stage(deal) == "Closed won"
    assert hubspot.client.deal_stage("999") is None
    with pytest.raises(ValueError, match="not a deal id"):
        hubspot.client.deal_stage("1/../../contacts")


def test_the_setup_can_be_repeated(hubspot: FakeHubSpot) -> None:
    assert hubspot.client.ensure_properties() == ["draftline_company", "draftline_signal"]
    assert hubspot.client.ensure_properties() == []
    assert hubspot.client.first_stage() == "Appointment scheduled"
