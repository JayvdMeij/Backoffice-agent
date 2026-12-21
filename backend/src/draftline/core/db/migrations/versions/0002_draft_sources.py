"""Keep the input, the source text and the view of a draft, and protect them too."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"

# Compares whole rows without the columns of a decision, so a column that is added later is
# protected without another change here.
GUARD = """
CREATE OR REPLACE FUNCTION guard_draft() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    decision text[] := ARRAY['status', 'decided_by', 'decided_at', 'reason'];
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
    IF (to_jsonb(NEW) - decision) IS DISTINCT FROM (to_jsonb(OLD) - decision) THEN
        RAISE EXCEPTION 'the content of draft % cannot change', OLD.id;
    END IF;
    RETURN NEW;
END $$;
"""


def upgrade() -> None:
    """Add the columns. Drafts that already exist keep them empty."""
    for name in ("input", "view", "sources"):
        op.add_column("drafts", sa.Column(name, postgresql.JSONB()))
    op.execute(GUARD)
