"""The mark of a library whose folder has just moved, until a scan settles it.

Revision ID: 0014
Revises: 0013

A library marked just moved asks about every comic that is gone, however few, and no record
takes the pages of another file, until a finished scan leaves nothing waiting. Libraries that
were there before have not just moved.
"""

import sqlalchemy as sa
from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "library", sa.Column("just_moved", sa.Boolean(), nullable=False, server_default=sa.false())
    )
