"""Record whether a library folder can be written to.

Revision ID: 0003
Revises: 0002
"""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "library", sa.Column("writable", sa.Boolean(), nullable=False, server_default=sa.false())
    )
    op.add_column("library", sa.Column("writable_reason", sa.String(), nullable=True))
