"""The history of each time a comic was finished, and reading a finished comic again.

Each comic finished before this is given one read, at the time it was last read, which is the
best there is. Its reader's name goes with it, so that a tab still open from before adds no
second one.

Revision ID: 0010
Revises: 0009
"""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "reading_progress",
        sa.Column("again", sa.Boolean(), nullable=False, server_default=sa.text("0")),
    )
    op.create_table(
        "comic_read",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("comic_id", sa.Integer(), nullable=False),
        sa.Column("read_at", sa.DateTime(), nullable=False),
        sa.Column("reading", sa.String(), nullable=True),
        sa.ForeignKeyConstraint(
            ["comic_id"],
            ["comic.id"],
            name="fk_comic_read_comic_id_comic",
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name="pk_comic_read"),
        # Also what a comic's reads are found by.
        sa.UniqueConstraint("comic_id", "reading", name="uq_comic_read_comic_id_reading"),
    )
    op.execute(
        "INSERT INTO comic_read (comic_id, read_at, reading)"
        " SELECT comic_id, last_read_at, reader FROM reading_progress WHERE finished"
        " ORDER BY comic_id"
    )
