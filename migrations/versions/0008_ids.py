"""Comic and library ids are never used again.

SQLite gives a new row the highest id plus one, so removing that row hands its id to the next. A
scan, a job or a browser that still holds the id would then act on something else.

Revision ID: 0008
Revises: 0007
"""

import sqlalchemy as sa
from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Only a new table can be given AUTOINCREMENT. Foreign keys are off during an upgrade, so
    # dropping the old one leaves the rows that point at it, and fires no delete trigger.
    for name in ("library", "comic"):
        with op.batch_alter_table(
            name, recreate="always", table_kwargs={"sqlite_autoincrement": True}
        ):
            pass
    # A trigger goes with the table it is on.
    op.execute(
        "CREATE TRIGGER comic_search_delete AFTER DELETE ON comic BEGIN"
        " DELETE FROM comic_search WHERE rowid = old.id;"
        " DELETE FROM comic_search_trigram WHERE rowid = old.id;"
        " END"
    )
    # Above ids that were removed before now but are still written down somewhere.
    _start_above(
        "comic",
        "SELECT id FROM comic",
        "SELECT json_extract(payload, '$.comic_id') FROM job",
        "SELECT value FROM library, json_each(library.waiting_ids)",
        "SELECT value FROM library, json_each(library.approved_ids)",
    )
    _start_above(
        "library",
        "SELECT id FROM library",
        "SELECT json_extract(payload, '$.library_id') FROM job",
    )


def _start_above(table: str, *queries: str) -> None:
    every = " UNION ALL ".join(queries)
    highest = op.get_bind().execute(
        sa.text(f"SELECT max(id) FROM (SELECT NULL AS id UNION ALL {every})")
    )
    if (seq := highest.scalar()) is None:
        return
    row = {"name": table, "seq": seq}
    op.get_bind().execute(sa.text("DELETE FROM sqlite_sequence WHERE name = :name"), row)
    op.get_bind().execute(
        sa.text("INSERT INTO sqlite_sequence (name, seq) VALUES (:name, :seq)"), row
    )
