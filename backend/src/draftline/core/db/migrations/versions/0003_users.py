"""Users and sessions. The database checks that a decision comes from an active reviewer.

See docs/adr/0012-login.md.
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"

GUARD = """
CREATE FUNCTION guard_decision() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM 1 FROM users
        WHERE username = NEW.decided_by AND role = 'reviewer' AND active FOR SHARE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'only an active reviewer can decide';
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER guard_decision BEFORE UPDATE ON drafts
    FOR EACH ROW WHEN (OLD.status = 'pending' AND NEW.status <> 'pending')
    EXECUTE FUNCTION guard_decision();
"""


def upgrade() -> None:
    """Create the tables and the check."""
    now = sa.text("now()")
    timestamp = sa.DateTime(timezone=True)
    op.create_table(
        "users",
        sa.Column("username", sa.Text(), nullable=False),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("role", sa.Text(), nullable=False),
        sa.Column("active", sa.Boolean(), server_default=sa.true(), nullable=False),
        sa.Column("created_at", timestamp, server_default=now, nullable=False),
        sa.CheckConstraint("role IN ('reviewer', 'viewer')", name="role"),
        sa.PrimaryKeyConstraint("username", name="pk_users"),
    )
    op.create_table(
        "sessions",
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("username", sa.Text(), nullable=False),
        sa.Column("created_at", timestamp, server_default=now, nullable=False),
        sa.Column("expires_at", timestamp, nullable=False),
        sa.ForeignKeyConstraint(["username"], ["users.username"], name="fk_sessions_username"),
        sa.PrimaryKeyConstraint("token_hash", name="pk_sessions"),
    )
    op.create_index("ix_sessions_username", "sessions", ["username"])
    op.create_foreign_key("fk_drafts_decided_by", "drafts", "users", ["decided_by"], ["username"])
    op.execute(GUARD)
