"""The newest check of each library's new folder, kept until the switch or a newer check.

Revision ID: 0015
Revises: 0014

A library has at most one check, and its id is never given out twice: the switch names the
check it is based on, so an id handed back out would name the wrong one. Removing the
library removes its check.
"""

import sqlalchemy as sa
from alembic import op

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "library_check",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("library_id", sa.Integer(), nullable=False),
        sa.Column("root_path", sa.String(), nullable=False),
        sa.Column("total", sa.Integer(), nullable=False),
        sa.Column("missing_ids", sa.JSON(), nullable=False),
        sa.Column("new_files", sa.Integer(), nullable=False),
        sa.Column("digest", sa.String(), nullable=False),
        sa.Column("looked", sa.Boolean(), nullable=False),
        sa.Column("job_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(
            ["library_id"],
            ["library.id"],
            name="fk_library_check_library_id_library",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_library_check"),
        sa.UniqueConstraint("library_id", name="uq_library_check_library_id"),
        sqlite_autoincrement=True,
    )
