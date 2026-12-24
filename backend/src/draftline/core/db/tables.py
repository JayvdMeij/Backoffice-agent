"""The database tables. Triggers that protect approvals are in the migrations."""

from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from pydantic import JsonValue
from sqlalchemy import (
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    MetaData,
    Numeric,
    Text,
    func,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Base class. Constraint names are fixed, so migrations can refer to them."""

    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_name)s",
            "uq": "uq_%(table_name)s_%(column_0_name)s",
            "ck": "ck_%(table_name)s_%(constraint_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map = {str: Text, datetime: DateTime(timezone=True), date: Date}  # noqa: RUF012


class RunRow(Base):
    """One execution of a workflow on one input."""

    __tablename__ = "runs"
    __table_args__ = (
        CheckConstraint("status IN ('running', 'succeeded', 'failed')", name="status"),
        CheckConstraint("mode IN ('mock', 'live')", name="mode"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    workflow: Mapped[str]
    workflow_version: Mapped[str]
    mode: Mapped[str]
    as_of: Mapped[date]
    status: Mapped[str] = mapped_column(default="running")
    error: Mapped[str | None]
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6), default=Decimal(0))
    started_at: Mapped[datetime] = mapped_column(server_default=func.now())
    finished_at: Mapped[datetime | None]
    input_hash: Mapped[str | None] = mapped_column(index=True)
    """Recognises the same input. Empty for runs from before migration 0005 without a draft."""


class BatchRow(Base):
    """One round of the daily job. It also tells when looking for input failed."""

    __tablename__ = "batches"
    __table_args__ = (
        CheckConstraint("status IN ('running', 'succeeded', 'failed')", name="status"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    workflow: Mapped[str]
    status: Mapped[str] = mapped_column(default="running")
    prepared: Mapped[int] = mapped_column(default=0)
    skipped: Mapped[int] = mapped_column(default=0)
    failed: Mapped[int] = mapped_column(default=0)
    error: Mapped[str | None]
    started_at: Mapped[datetime] = mapped_column(server_default=func.now())
    finished_at: Mapped[datetime | None]


class StepRow(Base):
    """One model call in a run. Holds no source text."""

    __tablename__ = "steps"

    id: Mapped[int] = mapped_column(primary_key=True)
    run_id: Mapped[UUID] = mapped_column(ForeignKey("runs.id", ondelete="CASCADE"), index=True)
    name: Mapped[str]
    status: Mapped[str]
    model: Mapped[str]
    prompt: Mapped[str]
    prompt_hash: Mapped[str]
    input_refs: Mapped[list[str]] = mapped_column(JSONB)
    input_hash: Mapped[str]
    input_tokens: Mapped[int]
    output_tokens: Mapped[int]
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6))
    duration_ms: Mapped[int]
    output: Mapped[JsonValue] = mapped_column(JSONB(none_as_null=True), nullable=True)
    error: Mapped[str | None]
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class DraftRow(Base):
    """A draft and the decision about it."""

    __tablename__ = "drafts"
    __table_args__ = (
        CheckConstraint("status IN ('pending', 'approved', 'rejected')", name="status"),
        CheckConstraint(
            "(status = 'pending') = (decided_by IS NULL) "
            "AND (status = 'pending') = (decided_at IS NULL)",
            name="decision_complete",
        ),
        CheckConstraint(
            "status <> 'rejected' OR (reason IS NOT NULL AND btrim(reason) <> '')",
            name="rejection_has_reason",
        ),
        CheckConstraint(
            "edited_text IS NULL OR (status = 'approved' AND btrim(edited_text) <> '')",
            name="edited_when_approved",
        ),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    run_id: Mapped[UUID] = mapped_column(ForeignKey("runs.id"), index=True)
    workflow: Mapped[str]
    workflow_version: Mapped[str]
    payload: Mapped[dict[str, JsonValue]] = mapped_column(JSONB)
    payload_hash: Mapped[str]
    # Empty for drafts from before migration 0002.
    input: Mapped[dict[str, JsonValue] | None] = mapped_column(JSONB(none_as_null=True))
    view: Mapped[dict[str, JsonValue] | None] = mapped_column(JSONB(none_as_null=True))
    """What the reviewer sees. Saved, so a later version of the code cannot change it."""
    sources: Mapped[list[dict[str, JsonValue]] | None] = mapped_column(JSONB(none_as_null=True))
    status: Mapped[str] = mapped_column(default="pending", index=True)
    decided_by: Mapped[str | None] = mapped_column(ForeignKey("users.username"))
    decided_at: Mapped[datetime | None]
    reason: Mapped[str | None]
    edited_text: Mapped[str | None]
    """The text as the reviewer changed it. The payload keeps what the workflow made."""
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class EvalCaseRow(Base):
    """A rejected draft that became an eval case. The case itself is a file."""

    __tablename__ = "eval_cases"

    draft_id: Mapped[UUID] = mapped_column(ForeignKey("drafts.id"), primary_key=True)
    case_id: Mapped[str] = mapped_column(unique=True)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.username"))
    result: Mapped[dict[str, JsonValue]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class UserRow(Base):
    """Someone who can sign in."""

    __tablename__ = "users"
    __table_args__ = (CheckConstraint("role IN ('reviewer', 'viewer')", name="role"),)

    username: Mapped[str] = mapped_column(primary_key=True)
    password_hash: Mapped[str]
    role: Mapped[str]
    active: Mapped[bool] = mapped_column(server_default=true(), default=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())


class SessionRow(Base):
    """A signed-in browser. Holds a hash, so a stolen copy of the table is useless."""

    __tablename__ = "sessions"

    token_hash: Mapped[str] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(ForeignKey("users.username"), index=True)
    created_at: Mapped[datetime] = mapped_column(server_default=func.now())
    expires_at: Mapped[datetime]


class ExecutionRow(Base):
    """The one time an approved draft is carried out."""

    __tablename__ = "executions"
    __table_args__ = (
        CheckConstraint("status IN ('started', 'succeeded', 'failed')", name="status"),
    )

    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    draft_id: Mapped[UUID] = mapped_column(ForeignKey("drafts.id"), unique=True)
    status: Mapped[str] = mapped_column(default="started")
    result: Mapped[JsonValue] = mapped_column(JSONB(none_as_null=True), nullable=True)
    error: Mapped[str | None]
    started_at: Mapped[datetime] = mapped_column(server_default=func.now())
    finished_at: Mapped[datetime | None]


class FollowUpRow(Base):
    """The state of an approved draft in another system. Only changes are saved."""

    __tablename__ = "follow_ups"

    id: Mapped[int] = mapped_column(primary_key=True)
    draft_id: Mapped[UUID] = mapped_column(ForeignKey("drafts.id"), index=True)
    state: Mapped[str]
    seen_at: Mapped[datetime] = mapped_column(server_default=func.now())
