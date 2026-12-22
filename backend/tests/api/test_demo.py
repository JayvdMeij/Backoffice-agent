from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from draftline.api.app import create_app
from draftline.core.auth import Accounts
from draftline.core.config import Settings
from draftline.core.db.tables import UserRow
from draftline.core.demo import load_plan, seed
from tests.api.conftest import ROOT

pytestmark = pytest.mark.db


@pytest.fixture
def demo(
    settings: Settings, sessions: sessionmaker[Session], monkeypatch: pytest.MonkeyPatch
) -> Iterator[TestClient]:
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    changed = settings.model_copy(
        update={"demo": True, "evals_dir": ROOT / "evals", "rate_limit_per_user": 20}
    )
    assert seed(sessions, changed) == len(load_plan(ROOT / "fixtures" / "demo.yaml"))
    assert seed(sessions, changed) == 0, "a second time adds nothing"
    with TestClient(create_app(changed)) as client:
        yield client


def test_a_visitor_sees_every_kind_of_draft_and_changes_nothing(demo: TestClient) -> None:
    assert demo.post("/demo-login").json() == {"username": "demo", "role": "viewer"}

    drafts = demo.get("/drafts").json()["drafts"]

    assert {draft["status"] for draft in drafts} == {"pending", "approved", "rejected"}
    assert {"go", "no_go", "needs_human"} <= {draft["outcome"] for draft in drafts}
    waiting = next(draft["id"] for draft in drafts if draft["status"] == "pending")
    rejected = next(draft["id"] for draft in drafts if draft["status"] == "rejected")
    assert demo.post(f"/drafts/{waiting}/approve").status_code == 403
    assert demo.post(f"/drafts/{waiting}/reject", json={"reason": "x"}).status_code == 403
    correction: dict[str, dict[str, list[str]]] = {"correction": {}}
    assert demo.post(f"/drafts/{rejected}/eval-case", json=correction).status_code == 403


def test_nobody_in_the_demo_can_decide(demo: TestClient, sessions: sessionmaker[Session]) -> None:
    with sessions() as session:
        reviewer = session.get(UserRow, "example-reviewer")

    assert reviewer is not None
    assert not reviewer.active


def test_visitors_do_not_use_up_each_others_requests(demo: TestClient) -> None:
    other = TestClient(demo.app)
    demo.post("/demo-login")
    other.post("/demo-login")

    assert [demo.get("/me").status_code for _ in range(21)] == [200] * 20 + [429]
    assert other.get("/me").status_code == 200


def test_wrong_passwords_do_not_lock_visitors_out(demo: TestClient) -> None:
    for _ in range(6):
        demo.post("/login", json={"username": "demo", "password": "a wrong password"})

    assert demo.post("/demo-login").status_code == 200


def test_there_is_no_demo_login_outside_the_demo(settings: Settings, tmp_path: Path) -> None:
    with TestClient(create_app(settings)) as client:
        assert client.post("/demo-login").status_code == 404


def test_a_reviewer_never_gets_in_without_a_password(sessions: sessionmaker[Session]) -> None:
    accounts = Accounts(sessions)

    assert accounts.sign_in_without_password("rita") is None
    assert accounts.sign_in_without_password("nobody") is None
    assert accounts.sign_in_without_password("vic") is not None
    with sessions() as session:
        assert session.scalar(select(UserRow.role).where(UserRow.username == "vic")) == "viewer"
