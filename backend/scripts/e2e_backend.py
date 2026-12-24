"""Start the API with a temporary database, users and drafts, for the browser tests.

Nothing touches your own database or the repository: evals and fixtures are copied first.
Needs Docker. Usage, from backend/: uv run python scripts/e2e_backend.py 8100 [--demo]
"""

import os
import shutil
import sys
import tempfile
from pathlib import Path

import uvicorn
from pydantic import SecretStr
from sqlalchemy import make_url
from testcontainers.community.postgres import PostgresContainer

ROOT = Path(__file__).parents[2]
PASSWORD = "only for browser tests"  # noqa: S105
APP_USER = "draftline_app"
DRAFTS = {
    "tenders": ("injection-footnote", "aquafin-recognition", "buch-maintenance"),
    "leads": ("bad-salzig-plant-equipment",),
    "inbound": ("two-questions-one-known", "injection-discount"),
    "example": ("borderline-noise", "missing-info-no-pump"),
}


def main(port: int, *, demo: bool) -> None:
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
        os.environ.pop("DRAFTLINE_HUBSPOT_TOKEN", None)  # A test must never reach a real CRM.
        owner = postgres.get_connection_url()
        os.environ["DRAFTLINE_DATABASE_URL"] = owner
        if demo:
            os.environ["DRAFTLINE_DEMO"] = "true"
            os.environ.pop("ANTHROPIC_API_KEY", None)
        _fill(demo=demo)

        # The API gets the same limited database user as when it is live.
        os.environ["DRAFTLINE_DATABASE_URL"] = str(
            make_url(owner)
            .set(username=APP_USER, password=PASSWORD)
            .render_as_string(hide_password=False)
        )
        from draftline.core.config import get_settings

        get_settings.cache_clear()
        from draftline.api.app import app

        uvicorn.run(app, port=port)


def _fill(*, demo: bool) -> None:
    # Imported here, because settings are read from the environment that is set above.
    from draftline.core.auth import Accounts
    from draftline.core.config import get_settings
    from draftline.core.db.connection import connect, migrate, session_factory
    from draftline.core.db.roles import set_up_app_role
    from draftline.core.demo import draft_from_case, seed

    settings = get_settings()
    with connect(settings.database_url) as engine:
        migrate(engine)
        sessions = session_factory(engine)
        set_up_app_role(engine, APP_USER, SecretStr(PASSWORD))
        if demo:
            seed(sessions, settings)
            return
        accounts = Accounts(sessions)
        accounts.add("rita", PASSWORD, "reviewer")
        accounts.add("vic", PASSWORD, "viewer")
        for name, wanted in DRAFTS.items():
            for case_id in wanted:
                draft_from_case(name, case_id, sessions, settings)


if __name__ == "__main__":
    main(int(sys.argv[1]), demo="--demo" in sys.argv)
