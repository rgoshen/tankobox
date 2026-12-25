"""What the scanner keeps between scans.

Revision ID: 0004
Revises: 0003
"""

import sqlalchemy as sa
from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "library", sa.Column("pending_missing", sa.Integer(), nullable=False, server_default="0")
    )
    op.add_column("library", sa.Column("approved_missing", sa.Integer(), nullable=True))
    op.add_column("comic", sa.Column("filename_type", sa.String(length=16), nullable=True))
