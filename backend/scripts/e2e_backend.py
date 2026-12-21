"""Start the API with a temporary database, users and drafts, for the browser tests.

Nothing touches your own database or the repository: evals and fixtures are copied first.
Needs Docker. Usage, from backend/: uv run python scripts/e2e_backend.py 8100
"""

import os
import shutil
import sys
import tempfile
from decimal import Decimal
from pathlib import Path

import uvicorn
from testcontainers.community.postgres import PostgresContainer

ROOT = Path(__file__).parents[2]
PASSWORD = "only for browser tests"  # noqa: S105
DRAFTS = {
    "tenders": ("injection-footnote", "aquafin-recognition", "buch-maintenance"),
    "example": ("borderline-noise", "missing-info-no-pump"),
}


def main(port: int) -> None:
    """Prepare everything and keep serving until the process is stopped."""
    with (
        tempfile.TemporaryDirectory() as folder,
        PostgresContainer("postgres:17-alpine", driver="psycopg") as postgres,
    ):
        copy = Path(folder)
        for name in ("evals", "fixtures"):
            shutil.copytree(ROOT / name, copy / name)
            os.environ[f"DRAFTLINE_{name.upper()}_DIR"] = str(copy / name)
        os.environ["DRAFTLINE_CACHE_DIR"] = str(copy / "cache")
        os.environ["DRAFTLINE_OUTBOX_DIR"] = str(copy / "outbox")
        os.environ["DRAFTLINE_DATABASE_URL"] = postgres.get_connection_url()
        _fill()
        from draftline.api.app import app

        uvicorn.run(app, port=port)


def _fill() -> None:
    # Imported here, because settings are read from the environment that is set above.
    from draftline.core.auth import Accounts
    from draftline.core.config import get_settings
    from draftline.core.db.connection import connect, migrate, session_factory
    from draftline.core.evals.cases import load_cases
    from draftline.core.llm.budget import Budget
    from draftline.core.llm.replay import ReplayBackend
    from draftline.core.runner import prepare_draft
    from draftline.core.workflow import get_workflow

    settings = get_settings()
    with connect(settings.database_url) as engine:
        migrate(engine)
        sessions = session_factory(engine)
        accounts = Accounts(sessions)
        accounts.add("rita", PASSWORD, "reviewer")
        accounts.add("vic", PASSWORD, "viewer")
        for name, wanted in DRAFTS.items():
            workflow = get_workflow(name)
            evals = settings.evals_dir / name
            cases = {case.id: case for case in load_cases(evals / "cases")}
            for case in (cases[case_id] for case_id in wanted):
                prepare_draft(
                    workflow,
                    workflow.input_model.model_validate(case.input),
                    sessions=sessions,
                    backend=ReplayBackend(evals / "recordings"),
                    model=settings.model,
                    budget=Budget(Decimal(1)),
                    mode="mock",
                    as_of=case.as_of,
                )


if __name__ == "__main__":
    main(int(sys.argv[1]))
