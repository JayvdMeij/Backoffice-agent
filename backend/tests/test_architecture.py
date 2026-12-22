"""Rules about the code itself that are easy to break without noticing."""

import re
from pathlib import Path

import pytest

SOURCE = Path(__file__).parents[1] / "src" / "draftline"
CLOCK = re.compile(r"\b(?:date\.today|datetime\.(?:now|utcnow|today)|time\.(?:time|localtime))\(")
FILES = [p for folder in ("core", "ted", "workflows") for p in (SOURCE / folder).rglob("*.py")]


@pytest.mark.parametrize("path", FILES, ids=lambda p: p.relative_to(SOURCE).as_posix())
def test_core_and_workflows_never_read_the_clock(path: Path) -> None:
    assert not CLOCK.search(path.read_text(encoding="utf-8")), "use RunContext.as_of"


def test_only_the_approval_queue_issues_approved_drafts() -> None:
    users = {
        p.relative_to(SOURCE).as_posix()
        for p in SOURCE.rglob("*.py")
        if "issue_approved_draft" in p.read_text(encoding="utf-8")
    }

    assert users <= {"core/drafts.py", "core/approval.py"}


def test_only_the_live_backend_creates_an_anthropic_client() -> None:
    users = {
        p.relative_to(SOURCE).as_posix()
        for p in SOURCE.rglob("*.py")
        if re.search(r"^import anthropic|Anthropic\(", p.read_text(encoding="utf-8"), re.MULTILINE)
    }

    assert users == {"core/llm/live.py"}


def test_only_one_module_opens_connections() -> None:
    """Everything else must use ``outbound_client``, which checks the host and the address."""
    opens = re.compile(
        r"httpx2\.(?:Async)?(?:Client|HTTPTransport)\(|httpx2\.(?:get|post|put|request|stream)\("
        r"|DefaultHttpxClient|^\s*(?:import|from) (?:socket|requests|aiohttp)\b"
        r"|http\.client|urllib\.request",
        re.MULTILINE,
    )
    users = {
        p.relative_to(SOURCE).as_posix()
        for p in SOURCE.rglob("*.py")
        if opens.search(p.read_text(encoding="utf-8"))
    }

    assert users == {"core/http.py"}


def test_the_core_does_not_name_a_workflow() -> None:
    names = [p.name for p in (SOURCE / "workflows").iterdir() if (p / "__init__.py").exists()]

    for path in (SOURCE / "core").rglob("*.py"):
        for name in names:
            assert f"workflows.{name}" not in path.read_text(encoding="utf-8"), path
