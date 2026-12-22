"""Rounds of the daily job, and a hash to recognise input that was done before."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

from draftline.core.drafts import payload_hash

revision = "0005"
down_revision = "0004"


def upgrade() -> None:
    """Create the table, and fill the hash for runs whose input was saved."""
    timestamp = sa.DateTime(timezone=True)
    op.create_table(
        "batches",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("workflow", sa.Text(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False),
        sa.Column("prepared", sa.Integer(), nullable=False),
        sa.Column("skipped", sa.Integer(), nullable=False),
        sa.Column("failed", sa.Integer(), nullable=False),
        sa.Column("error", sa.Text()),
        sa.Column("started_at", timestamp, server_default=sa.text("now()"), nullable=False),
        sa.Column("finished_at", timestamp),
        sa.CheckConstraint("status IN ('running', 'succeeded', 'failed')", name="status"),
        sa.PrimaryKeyConstraint("id", name="pk_batches"),
    )
    op.add_column("runs", sa.Column("input_hash", sa.Text()))
    op.create_index("ix_runs_input_hash", "runs", ["input_hash"])

    runs = sa.table("runs", sa.column("id", sa.Uuid()), sa.column("input_hash", sa.Text()))
    drafts = sa.table(
        "drafts", sa.column("run_id", sa.Uuid()), sa.column("input", postgresql.JSONB())
    )
    connection = op.get_bind()
    saved = connection.execute(
        sa.select(drafts.c.run_id, drafts.c.input).where(drafts.c.input.is_not(None))
    )
    for run_id, item in saved.all():
        connection.execute(
            sa.update(runs).where(runs.c.id == run_id).values(input_hash=payload_hash(item))
        )
