"""Which comics are waiting to be confirmed as missing, not only how many.

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # SQLite drops the column in place, so the table need not be rebuilt.
    op.drop_column("library", "approved_missing")
    for name in ("waiting_ids", "approved_ids"):
        op.add_column("library", sa.Column(name, sa.JSON(), nullable=False, server_default="[]"))
