"""Remember which rejected drafts became an eval case, and who made it."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004"
down_revision = "0003"


def upgrade() -> None:
    """Create the table."""
    op.create_table(
        "eval_cases",
        sa.Column("draft_id", sa.Uuid(), nullable=False),
        sa.Column("case_id", sa.Text(), nullable=False),
        sa.Column("created_by", sa.Text(), nullable=False),
        sa.Column("result", postgresql.JSONB(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["draft_id"], ["drafts.id"], name="fk_eval_cases_draft_id"),
        sa.ForeignKeyConstraint(
            ["created_by"], ["users.username"], name="fk_eval_cases_created_by"
        ),
        sa.PrimaryKeyConstraint("draft_id", name="pk_eval_cases"),
        sa.UniqueConstraint("case_id", name="uq_eval_cases_case_id"),
    )
