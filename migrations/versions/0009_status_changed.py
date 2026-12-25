"""When a comic's reading status last changed.

Progress saved before this has no such time, so it is given when the comic was last read, which is
the best there is.

Revision ID: 0009
Revises: 0008
"""

import sqlalchemy as sa
from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("reading_progress", sa.Column("status_changed_at", sa.DateTime()))
    op.execute("UPDATE reading_progress SET status_changed_at = last_read_at")
