"""From a rejected draft to a case that fails until the mistake is fixed."""

import shutil
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from draftline.core.config import Settings, get_settings
from draftline.core.evals.cases import load_cases
from draftline.core.llm.budget import Budget
from draftline.core.llm.replay import ReplayBackend
from draftline.core.runner import prepare_draft
from draftline.workflows.tenders import workflow
from draftline.workflows.tenders.schemas import TenderInput
from tests.api.conftest import ROOT, Prepare, SignIn

pytestmark = pytest.mark.db

NUMBER = "762807-2026"
NO_GO = {"decision": ["no_go"], "criteria": ["credentials"], "hidden_instruction": ["no"]}
# Any: the JSON the dashboard gets.
Json = dict[str, Any]


@pytest.fixture
def repository(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> Settings:
    """A repository without the notice, and a cache that has it and the answer about it."""
    fixtures = settings.cache_dir.parent / "fixtures"
    fixtures.mkdir()
    shutil.copy(ROOT / "fixtures" / "company_profile.yaml", fixtures)
    (settings.cache_dir / "ted").mkdir(parents=True)
    shutil.copy(ROOT / "fixtures" / "ted" / f"{NUMBER}.xml", settings.cache_dir / "ted")
    shutil.copytree(
        ROOT / "evals" / "tenders" / "recordings", settings.cache_dir / "recordings" / "tenders"
    )
    settings.fixtures_dir = fixtures
    for name in ("fixtures_dir", "cache_dir"):
        monkeypatch.setattr(get_settings(), name, getattr(settings, name))
    return settings


@pytest.fixture
def rejected(repository: Settings, sessions: sessionmaker[Session], sign_in: SignIn) -> str:
    """A draft about a notice on TED that a reviewer rejected."""
    draft_id: UUID = prepare_draft(
        workflow,
        TenderInput(notice=NUMBER),
        sessions=sessions,
        backend=ReplayBackend(repository.cache_dir / "recordings" / "tenders"),
        model="claude-sonnet-5-5",
        budget=Budget(Decimal(1)),
        mode="mock",
        as_of=date(2026, 11, 4),
    )
    reason = {"reason": "They demand a certificate. Ask anna@example.com."}
    assert sign_in("rita").post(f"/drafts/{draft_id}/reject", json=reason).status_code == 200
    return f"/drafts/{draft_id}/eval-case"


def make(client: TestClient, url: str, correction: Json = NO_GO) -> Json:
    answer = client.post(url, json={"correction": correction})
    assert answer.status_code == 200, answer.text
    made: Json = answer.json()["eval_case"]
    return made


def test_a_rejection_becomes_a_case_that_fails(
    rejected: str, repository: Settings, sign_in: SignIn
) -> None:
    made = make(sign_in("rita"), rejected)

    [case] = load_cases(repository.evals_dir / "tenders" / "cases")
    assert (case.id, case.split, case.origin) == (made["case_id"], "dev", "real")
    assert (case.category, case.as_of) == ("not_relevant", date(2026, 11, 4))
    assert case.input == {"fixture": f"{NUMBER}.xml"}
    assert case.expected.fields["failed_criteria"] == ["credentials"]
    assert case.why == "They demand a certificate. Ask [email]."
    assert made["outcome"] == "fails"
    assert "fields.decision" in made["failed_checks"]
    assert len(made["files"]) == 3, "the case, the notice and the recorded answer"
    for name in made["files"]:
        assert (repository.evals_dir.parent / name).exists(), name


def test_it_works_once(rejected: str, sign_in: SignIn) -> None:
    client = sign_in("rita")
    make(client, rejected)

    again = client.post(rejected, json={"correction": NO_GO})

    assert (again.status_code, again.json()["detail"]) == (
        409,
        "this draft already became an eval case",
    )
    assert client.get(rejected.removesuffix("/eval-case")).json()["correction_fields"] == []


def test_an_unknown_answer_needs_a_live_run(
    rejected: str, repository: Settings, sign_in: SignIn
) -> None:
    shutil.rmtree(repository.cache_dir / "recordings")

    assert make(sign_in("rita"), rejected)["outcome"] == "needs_live_run"


def test_without_write_access_it_shows_the_case(
    rejected: str, repository: Settings, sign_in: SignIn
) -> None:
    repository.evals_dir.write_text("a file where the folder should be", encoding="utf-8")

    made = make(sign_in("rita"), rejected)

    assert (made["outcome"], made["files"]) == ("not_saved", [])
    assert "decision: no_go" in made["yaml"]
    assert not (repository.fixtures_dir / "ted" / f"{NUMBER}.xml").exists(), "nothing is left"


def test_a_case_about_a_holdout_notice_stays_in_holdout(
    rejected: str, repository: Settings, sign_in: SignIn
) -> None:
    cases = repository.evals_dir / "tenders" / "cases"
    cases.mkdir(parents=True)
    text = (ROOT / "evals/tenders/cases/buch-maintenance.yaml").read_text(encoding="utf-8")
    (cases / "x.yaml").write_text(text.replace("split: dev", "split: holdout"), encoding="utf-8")

    assert make(sign_in("rita"), rejected)["split"] == "holdout"


@pytest.mark.parametrize(
    "correction",
    [
        {},
        NO_GO | {"decision": ["maybe"]},
        NO_GO | {"decision": ["go", "no_go"]},
        NO_GO | {"criteria": []},
        NO_GO | {"decision": ["go"]},
        NO_GO | {"extra": ["x"]},
    ],
)
def test_a_correction_that_makes_no_sense_is_refused(
    rejected: str, repository: Settings, sign_in: SignIn, correction: Json
) -> None:
    answer = sign_in("rita").post(rejected, json={"correction": correction})

    assert answer.status_code == 409
    assert not repository.evals_dir.exists()


def test_only_a_rejected_draft_becomes_a_case(sign_in: SignIn, prepare: Prepare) -> None:
    answer = sign_in("rita").post(f"/drafts/{prepare()}/eval-case", json={"correction": {}})

    assert answer.status_code == 409


def test_the_example_workflow_has_a_form_too(
    settings: Settings, sign_in: SignIn, prepare: Prepare
) -> None:
    client = sign_in("rita")
    draft = f"/drafts/{prepare()}"
    client.post(f"{draft}/reject", json={"reason": "not urgent"})

    fields = client.get(draft).json()["correction_fields"]
    made = make(client, f"{draft}/eval-case", {"urgency": ["low"], "missing": []})

    assert [field["name"] for field in fields] == ["urgency", "missing"]
    assert made["outcome"] == "needs_live_run"
