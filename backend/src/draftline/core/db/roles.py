"""Database users that cannot switch off the approval rules.

The owner of the tables runs the migrations and manages users. The API and the daily job
sign in as the user of the application, and the MCP server as one that cannot decide.
See ADR 0007, ADR 0013 and ADR 0019.
"""

from collections.abc import Mapping

from psycopg import Connection, sql
from pydantic import SecretStr
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session

# Every table is listed, so a new one is a conscious choice. A test guards this.
RIGHTS = {
    "runs": "SELECT, INSERT, UPDATE",
    "steps": "SELECT, INSERT",
    "batches": "SELECT, INSERT, UPDATE",
    "drafts": "SELECT, INSERT, UPDATE",
    "executions": "SELECT, INSERT, UPDATE",
    "eval_cases": "SELECT, INSERT",
    "follow_ups": "SELECT, INSERT",
    # Locking a row needs a right to update something. This column decides nothing, so the
    # application cannot make itself a reviewer.
    "users": "SELECT, UPDATE (created_at)",
    "sessions": "SELECT, INSERT, DELETE",
}

# The MCP server adds drafts and reads them. Without UPDATE on drafts it cannot approve or
# reject, whatever its code does. None means that the table is closed on purpose.
MCP_RIGHTS = {
    "runs": "SELECT, INSERT, UPDATE (status, error, cost_usd, finished_at)",
    "steps": "SELECT, INSERT",
    "batches": None,
    "drafts": "SELECT, INSERT",
    "executions": "SELECT",
    "eval_cases": "SELECT",
    "follow_ups": "SELECT",
    "users": None,
    "sessions": None,
}


def set_up_app_role(engine: Engine, name: str, password: SecretStr) -> None:
    """Create or update the user of the API and the daily job."""
    _set_up(engine, name, password, RIGHTS)


def set_up_mcp_role(engine: Engine, name: str, password: SecretStr) -> None:
    """Create or update the user of the MCP server."""
    _set_up(engine, name, password, MCP_RIGHTS)


def can_decide(session: Session) -> bool:
    """Tell whether this user could approve a draft or save that it was carried out."""
    query = text(
        "SELECT has_any_column_privilege('drafts', 'UPDATE')"
        " OR has_any_column_privilege('executions', 'INSERT, UPDATE')"
    )
    return bool(session.scalar(query))


def _set_up(
    engine: Engine, name: str, password: SecretStr, rights_per_table: Mapping[str, str | None]
) -> None:
    """Create the user, or bring its password and rights up to date. Safe to repeat."""
    role = sql.Identifier(name)
    with engine.begin() as connection:
        driver = connection.connection.driver_connection
        assert isinstance(driver, Connection)  # noqa: S101 - tells mypy which driver this is
        # Hashed here, so the password itself never reaches the logs of the database.
        hashed = driver.pgconn.encrypt_password(
            password.get_secret_value().encode(), name.encode(), b"scram-sha-256"
        ).decode()
        found = driver.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [name]).fetchone()
        verb = sql.SQL("ALTER" if found else "CREATE")
        driver.execute(
            sql.SQL("{} ROLE {} LOGIN PASSWORD {}").format(verb, role, sql.Literal(hashed))
        )
        row = driver.execute("SELECT current_database()").fetchone()
        assert row is not None  # noqa: S101
        database = sql.Identifier(row[0])
        for statement in (
            # Another environment on the same server must not be able to connect here.
            sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(database),
            sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(database, role),
            sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(role),
            sql.SQL("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM {}").format(role),
            sql.SQL("GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO {}").format(role),
        ):
            driver.execute(statement)
        for table, rights in rights_per_table.items():
            if rights is None:
                continue
            driver.execute(
                sql.SQL("GRANT {} ON {} TO {}").format(sql.SQL(rights), sql.Identifier(table), role)
            )
