"""Runs, steps, drafts and executions, with triggers that enforce approval.

See docs/adr/0007-enforcing-approval.md.
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None

GUARDS = """
CREATE FUNCTION guard_draft() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'pending' THEN
            RAISE EXCEPTION 'a new draft must be pending';
        END IF;
        RETURN NEW;
    END IF;
    IF OLD.status <> 'pending' THEN
        RAISE EXCEPTION 'the decision about draft % is final', OLD.id;
    END IF;
    IF TG_OP = 'DELETE' THEN
        RETURN OLD;
    END IF;
    IF (NEW.id, NEW.run_id, NEW.workflow, NEW.workflow_version, NEW.payload, NEW.payload_hash,
        NEW.created_at)
       IS DISTINCT FROM
       (OLD.id, OLD.run_id, OLD.workflow, OLD.workflow_version, OLD.payload, OLD.payload_hash,
        OLD.created_at)
    THEN
        RAISE EXCEPTION 'the content of draft % cannot change', OLD.id;
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER guard_draft BEFORE INSERT OR UPDATE OR DELETE ON drafts
    FOR EACH ROW EXECUTE FUNCTION guard_draft();

CREATE FUNCTION guard_execution() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    draft_status text;
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'an execution cannot be deleted, or its draft could run twice';
    END IF;
    IF TG_OP = 'INSERT' THEN
        SELECT status INTO draft_status FROM drafts WHERE id = NEW.draft_id FOR SHARE;
        IF draft_status IS DISTINCT FROM 'approved' THEN
            RAISE EXCEPTION 'draft % is not approved', NEW.draft_id;
        END IF;
        IF NEW.status <> 'started' THEN
            RAISE EXCEPTION 'a new execution must be started';
        END IF;
        RETURN NEW;
    END IF;
    IF OLD.status <> 'started' OR (NEW.id, NEW.draft_id, NEW.started_at)
       IS DISTINCT FROM (OLD.id, OLD.draft_id, OLD.started_at)
    THEN
        RAISE EXCEPTION 'execution % cannot change', OLD.id;
    END IF;
    RETURN NEW;
END $$;

CREATE TRIGGER guard_execution BEFORE INSERT OR UPDATE OR DELETE ON executions
    FOR EACH ROW EXECUTE FUNCTION guard_execution();
"""


def upgrade() -> None:
    """Create the tables and their guards."""
    now = sa.text("now()")
    timestamp = sa.DateTime(timezone=True)
    json = postgresql.JSONB()

    op.create_table(
        "runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workflow", sa.Text(), nullable=False),
        sa.Column("workflow_version", sa.Text(), nullable=False),
        sa.Column("mode", sa.Text(), nullable=False),
        sa.Column("as_of", sa.Date(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("error", sa.Text()),
        sa.Column("cost_usd", sa.Numeric(12, 6), nullable=False),
        sa.Column("started_at", timestamp, server_default=now, nullable=False),
        sa.Column("finished_at", timestamp),
        sa.CheckConstraint("status IN ('running', 'succeeded', 'failed')", name="status"),
        sa.CheckConstraint("mode IN ('mock', 'live')", name="mode"),
        sa.PrimaryKeyConstraint("id", name="pk_runs"),
    )
    op.create_table(
        "steps",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("prompt_hash", sa.Text(), nullable=False),
        sa.Column("input_refs", json, nullable=False),
        sa.Column("input_hash", sa.Text(), nullable=False),
        sa.Column("input_tokens", sa.Integer(), nullable=False),
        sa.Column("output_tokens", sa.Integer(), nullable=False),
        sa.Column("cost_usd", sa.Numeric(12, 6), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("output", json),
        sa.Column("error", sa.Text()),
        sa.Column("created_at", timestamp, server_default=now, nullable=False),
        sa.ForeignKeyConstraint(
            ["run_id"], ["runs.id"], name="fk_steps_run_id", ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name="pk_steps"),
    )
    op.create_index("ix_steps_run_id", "steps", ["run_id"])
    op.create_table(
        "drafts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("workflow", sa.Text(), nullable=False),
        sa.Column("workflow_version", sa.Text(), nullable=False),
        sa.Column("payload", json, nullable=False),
        sa.Column("payload_hash", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("decided_by", sa.Text()),
        sa.Column("decided_at", timestamp),
        sa.Column("reason", sa.Text()),
        sa.Column("created_at", timestamp, server_default=now, nullable=False),
        sa.CheckConstraint("status IN ('pending', 'approved', 'rejected')", name="status"),
        sa.CheckConstraint(
            "(status = 'pending') = (decided_by IS NULL) "
            "AND (status = 'pending') = (decided_at IS NULL)",
            name="decision_complete",
        ),
        sa.CheckConstraint(
            "status <> 'rejected' OR (reason IS NOT NULL AND btrim(reason) <> '')",
            name="rejection_has_reason",
        ),
        sa.ForeignKeyConstraint(["run_id"], ["runs.id"], name="fk_drafts_run_id"),
        sa.PrimaryKeyConstraint("id", name="pk_drafts"),
    )
    op.create_index("ix_drafts_run_id", "drafts", ["run_id"])
    op.create_index("ix_drafts_status", "drafts", ["status"])
    op.create_table(
        "executions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("draft_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("result", json),
        sa.Column("error", sa.Text()),
        sa.Column("started_at", timestamp, server_default=now, nullable=False),
        sa.Column("finished_at", timestamp),
        sa.CheckConstraint("status IN ('started', 'succeeded', 'failed')", name="status"),
        sa.ForeignKeyConstraint(["draft_id"], ["drafts.id"], name="fk_executions_draft_id"),
        sa.PrimaryKeyConstraint("id", name="pk_executions"),
        sa.UniqueConstraint("draft_id", name="uq_executions_draft_id"),
    )
    op.execute(GUARDS)
