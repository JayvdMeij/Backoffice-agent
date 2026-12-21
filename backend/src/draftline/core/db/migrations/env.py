"""Alembic entry point. Always runs on the connection that ``migrate`` passes in."""

from alembic import context

from draftline.core.db.tables import Base

context.configure(connection=context.config.attributes["connection"], target_metadata=Base.metadata)
with context.begin_transaction():
    context.run_migrations()
