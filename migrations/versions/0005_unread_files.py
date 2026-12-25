"""Files the last scan could not read.

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "library", sa.Column("unread_files", sa.JSON(), nullable=False, server_default="{}")
    )
