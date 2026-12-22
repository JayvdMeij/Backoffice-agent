from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.orm import Session, sessionmaker

from draftline.api.app import create_app
from draftline.core.config import Settings
from draftline.core.db.tables import FollowUpRow
from draftline.workflows.example.workflow import ExampleWorkflow
from tests.api.conftest import PASSWORD, ROOT, Prepare, SignIn

pytestmark = pytest.mark.db

OPEN = {("GET", "/health"), ("GET", "/ready"), ("POST", "/login")}


def endpoints() -> Iterator[tuple[str, str]]:
    for path, methods in create_app(Settings()).openapi()["paths"].items():
        for method in methods:
            yield method.upper(), path


def test_everything_needs_a_sign_in_except_health_and_login(sign_in: SignIn) -> None:
    nobody = sign_in("")
    closed = set(endpoints()) - OPEN

    assert len(closed) >= 9
    for method, path in closed:
        filled = path.replace("{draft_id}", str(uuid4())).replace("{run_id}", str(uuid4()))
        assert nobody.request(method, filled).status_code == 401, (method, path)


def test_a_viewer_can_read_and_change_nothing(sign_in: SignIn, prepare: Prepare) -> None:
    draft = f"/drafts/{prepare()}"
    viewer = sign_in("vic")

    for method, path in endpoints():
        if method == "POST" and path.startswith("/drafts"):
            filled = path.replace("/drafts/{draft_id}", draft)
            assert viewer.post(filled, json={"reason": "no"}).status_code == 403, path
    assert viewer.get(draft).json()["status"] == "pending"


def test_the_cookie_is_out_of_reach_for_scripts_and_other_sites(sign_in: SignIn) -> None:
    cookie = (
        sign_in("")
        .post("/login", json={"username": "rita", "password": PASSWORD})
        .headers["set-cookie"]
    )

    assert "HttpOnly" in cookie
    assert "SameSite=strict" in cookie


def test_the_cookie_needs_https_in_production(
    settings: Settings, sign_in: SignIn, sessions: sessionmaker[Session]
) -> None:
    live = create_app(settings.model_copy(update={"environment": "production"}))
    with TestClient(live) as client:
        answer = client.post("/login", json={"username": "rita", "password": PASSWORD})

    assert "Secure" in answer.headers["set-cookie"]


def test_signing_out_ends_the_session(sign_in: SignIn) -> None:
    client = sign_in("rita")
    assert client.get("/me").json() == {"username": "rita", "role": "reviewer"}
    stolen = client.cookies["draftline_session"]

    assert client.post("/logout").status_code == 204

    client.cookies.set("draftline_session", stolen)
    assert client.get("/me").status_code == 401


def test_a_wrong_name_and_a_wrong_password_look_the_same(sign_in: SignIn) -> None:
    client = sign_in("")
    answers = [
        client.post("/login", json={"username": name, "password": "wrong password"})
        for name in ("rita", "nobody")
    ]

    assert [answer.status_code for answer in answers] == [401, 401]
    assert answers[0].json() == answers[1].json()


def test_guessing_is_stopped_after_five_attempts(sign_in: SignIn) -> None:
    client = sign_in("")
    guess = {"username": "rita", "password": "wrong password"}

    assert [client.post("/login", json=guess).status_code for _ in range(6)] == [401] * 5 + [429]
    assert client.post("/login", json=guess | {"password": PASSWORD}).status_code == 429


def test_a_reviewer_sees_the_draft_with_its_source(sign_in: SignIn, prepare: Prepare) -> None:
    draft_id = prepare()
    client = sign_in("rita")

    listed = client.get("/drafts", params={"status": "pending", "workflow": "example"}).json()
    draft = client.get(f"/drafts/{draft_id}").json()

    assert listed["total"] == 1
    assert listed["drafts"][0]["title"] == draft["view"]["title"] == "Work order for pump P-204"
    assert draft["sources"][0]["id"] == "note-001"
    assert client.get("/drafts", params={"status": "approved"}).json()["total"] == 0


def test_approving_carries_it_out_once(
    sign_in: SignIn, prepare: Prepare, settings: Settings
) -> None:
    draft_id = prepare()
    client = sign_in("rita")

    draft = client.post(f"/drafts/{draft_id}/approve").json()

    assert (draft["status"], draft["decided_by"]) == ("approved", "rita")
    assert draft["execution"]["status"] == "succeeded"
    assert len([*settings.outbox_dir.iterdir()]) == 1
    assert client.post(f"/drafts/{draft_id}/approve").status_code == 409
    assert client.post(f"/drafts/{draft_id}/reject", json={"reason": "no"}).status_code == 409


def test_a_draft_shows_what_became_of_it(
    sign_in: SignIn, prepare: Prepare, sessions: sessionmaker[Session]
) -> None:
    draft_id = prepare()
    client = sign_in("rita")
    client.post(f"/drafts/{draft_id}/approve")
    for state in ("New", "Won"):
        with sessions.begin() as session:
            session.add(FollowUpRow(draft_id=draft_id, state=state))

    seen = client.get(f"/drafts/{draft_id}").json()["follow_ups"]

    assert [item["state"] for item in seen] == ["Won", "New"]


def test_two_reviewers_at_once_decide_once(
    sign_in: SignIn, prepare: Prepare, settings: Settings
) -> None:
    draft_id = prepare()
    clients = [sign_in("rita") for _ in range(4)]

    with ThreadPoolExecutor(4) as pool:
        answers = pool.map(lambda c: c.post(f"/drafts/{draft_id}/approve").status_code, clients)

    assert sorted(answers) == [200, 409, 409, 409]
    assert len([*settings.outbox_dir.iterdir()]) == 1


def test_a_failed_action_is_shown(
    sign_in: SignIn, prepare: Prepare, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*_: object) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(ExampleWorkflow, "execute", broken)

    draft = sign_in("rita").post(f"/drafts/{prepare()}/approve").json()

    assert draft["status"] == "approved"
    assert draft["execution"] == {"status": "failed", "result": None, "error": "OSError: disk full"}


@pytest.mark.parametrize("reason", ["", "   ", "x" * 2001])
def test_a_rejection_needs_a_usable_reason(sign_in: SignIn, prepare: Prepare, reason: str) -> None:
    answer = sign_in("rita").post(f"/drafts/{prepare()}/reject", json={"reason": reason})

    assert answer.status_code == 422


def test_a_rejection_is_recorded(sign_in: SignIn, prepare: Prepare) -> None:
    draft = sign_in("rita").post(f"/drafts/{prepare()}/reject", json={"reason": " wrong "}).json()

    assert (draft["status"], draft["reason"], draft["decided_by"]) == ("rejected", "wrong", "rita")


@pytest.mark.parametrize("change", ["payload = '{}'", "view = NULL, sources = NULL"])
def test_a_draft_from_an_older_version_can_only_be_rejected(
    sign_in: SignIn, prepare: Prepare, sessions: sessionmaker[Session], change: str
) -> None:
    draft = f"/drafts/{prepare()}"
    with sessions.begin() as session:
        session.execute(text("SET LOCAL session_replication_role = replica"))
        session.execute(text(f"UPDATE drafts SET {change}"))  # noqa: S608
    client = sign_in("rita")

    if "view" in change:
        assert client.get(draft).json()["view"]["title"] == "Draft from an older version"
    assert "older version" in client.post(f"{draft}/approve").json()["detail"]
    assert client.post(f"{draft}/reject", json={"reason": "old"}).status_code == 200


def test_runs_show_their_steps(sign_in: SignIn, prepare: Prepare) -> None:
    draft_id = prepare()
    client = sign_in("vic")

    [run] = client.get("/runs").json()["runs"]
    detail = client.get(f"/runs/{run['id']}").json()

    assert (run["workflow"], run["steps"], run["status"]) == ("example", 1, "succeeded")
    assert detail["draft_id"] == str(draft_id)
    assert detail["steps"][0]["prompt"] == "triage.v1"


def test_ready_checks_the_database(sign_in: SignIn) -> None:
    assert sign_in("").get("/ready").json() == {"status": "ready"}


def test_unknown_things_are_not_found(sign_in: SignIn) -> None:
    client = sign_in("vic")

    for path in (f"/drafts/{uuid4()}", f"/runs/{uuid4()}", "/evals/tenders/nothing"):
        assert client.get(path).status_code == 404


def test_eval_runs_come_from_the_saved_files(settings: Settings, sign_in: SignIn) -> None:
    folder = settings.evals_dir / "results" / "tenders"
    folder.mkdir(parents=True)
    saved = (ROOT / "evals/tenders/baseline.json").read_bytes()
    (folder / "20261221T183009-live.json").write_bytes(saved)
    (folder / "20261221T183333-mock.json").write_bytes(saved)
    client = sign_in("vic")

    [run] = client.get("/evals").json()
    detail = client.get(f"/evals/tenders/{run['name']}").json()

    assert run["cases"] == {"passed": 61, "total": 62}
    assert run["categories"]["injection"] == {"passed": 17, "total": 17}
    assert [case["id"] for case in detail["failed"]] == ["liege-airport-fuel-depot"]


@pytest.mark.parametrize("name", ["..%2F..%2Fsecret", "..%5Csecret", "a.b"])
def test_an_eval_name_cannot_leave_the_folder(
    settings: Settings, sign_in: SignIn, tmp_path: Path, name: str
) -> None:
    (settings.evals_dir / "results").mkdir(parents=True)
    (tmp_path / "secret.json").write_text("{}", encoding="utf-8")

    assert sign_in("vic").get(f"/evals/tenders/{name}").status_code == 404
