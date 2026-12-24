"""The text of a draft as the reviewer changed it. It is a part of the decision.

See docs/adr/0018-edit-before-approval.md.
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"

# The same function as in 0002, with one more column that belongs to the decision. What the
# workflow made stays as it was.
GUARD = """
CREATE OR REPLACE FUNCTION guard_draft() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    decision text[] := ARRAY['status', 'decided_by', 'decided_at', 'reason', 'edited_text'];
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
    """Add the column. It can only be filled at the moment of approval."""
    op.add_column("drafts", sa.Column("edited_text", sa.Text()))
    op.create_check_constraint(
        "edited_when_approved",
        "drafts",
        "edited_text IS NULL OR (status = 'approved' AND btrim(edited_text) <> '')",
    )
    op.execute(GUARD)
