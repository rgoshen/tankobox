"""Searching and sorting: a second index, what keeps both in step, and reading order.

Revision ID: 0007
Revises: 0006
"""

from collections import defaultdict

import sqlalchemy as sa
from alembic import op

from tankobox.domain.search import SEARCH_COLUMNS, search_document, sort_keys

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("comic", sa.Column("title_sort", sa.String(), nullable=False, server_default=""))
    op.add_column("reading_progress", sa.Column("reader", sa.String(), nullable=True))
    op.add_column("reading_progress", sa.Column("sequence", sa.BigInteger(), nullable=True))
    # For Japanese, Chinese and Korean, which the word index can't take apart. The rowid is the
    # comic id, as in comic_search.
    op.execute("CREATE VIRTUAL TABLE comic_search_trigram USING fts5(text, tokenize = 'trigram')")
    # A search table can't have a foreign key, and SQLite uses the ids of removed comics again.
    # A migration that rebuilds the comic table must make this trigger again.
    op.execute(
        "CREATE TRIGGER comic_search_delete AFTER DELETE ON comic BEGIN"
        " DELETE FROM comic_search WHERE rowid = old.id;"
        " DELETE FROM comic_search_trigram WHERE rowid = old.id;"
        " END"
    )
    _index_existing()


def _index_existing() -> None:
    connection = op.get_bind()
    fields: defaultdict[int, dict[str, str]] = defaultdict(dict)
    for comic_id, name, value in connection.execute(
        sa.text("SELECT comic_id, name, value FROM comic_field")
    ):
        fields[comic_id][name] = value
    keys, words, unspaced = [], [], []
    for comic_id, path in connection.execute(sa.text("SELECT id, relative_path FROM comic")):
        series, _, _, title = sort_keys(fields[comic_id], path)
        columns, text = search_document(fields[comic_id], path)
        keys.append({"id": comic_id, "series": series, "title": title})
        words.append({"id": comic_id, **columns})
        unspaced.append({"id": comic_id, "text": text})
    connection.execute(sa.text("DELETE FROM comic_search"))
    if not keys:
        return
    connection.execute(
        sa.text("UPDATE comic SET series_sort = :series, title_sort = :title WHERE id = :id"), keys
    )
    names = ", ".join(SEARCH_COLUMNS)
    values = ", ".join(f":{name}" for name in SEARCH_COLUMNS)
    connection.execute(
        sa.text(f"INSERT INTO comic_search (rowid, {names}) VALUES (:id, {values})"), words
    )
    connection.execute(
        sa.text("INSERT INTO comic_search_trigram (rowid, text) VALUES (:id, :text)"), unspaced
    )
