"""Runs migrations on the connection that ``tankobox.infrastructure.db.upgrade`` provides."""

from alembic import context

from tankobox.infrastructure.tables import Base, include_name

context.configure(
    connection=context.config.attributes["connection"],
    target_metadata=Base.metadata,
    include_name=include_name,
    render_as_batch=True,
)

with context.begin_transaction():
    context.run_migrations()
