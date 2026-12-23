"""Searching and sorting: a second index, what keeps both in step, and reading order.

Revision ID: 0007
Revises: 0006
"""

import re
import unicodedata
from collections import defaultdict

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

# What follows is a copy of the folding and sorting rules as they were for this revision, so that
# the code can change without changing what an upgrade from 0006 does. A later change to
# ``domain/search.py`` needs a migration of its own that indexes again.
_NO_FILE = re.compile(r"\A/[0-9]+/")
_ACCENTS = re.compile(r"[\u0300-\u036f\u1ab0-\u1aff\u1dc0-\u1dff\u20d0-\u20ff\ufe20-\ufe2f]")
_UNSPACED = re.compile(
    r"([\u1100-\u11ff\u3005-\u3007\u3041-\u309f\u30a1-\u30fa\u30fc-\u312f\u3130-\u318f"
    r"\u31a0-\u31bf\u31f0-\u31ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\uf900-\ufaff"
    r"\U00020000-\U0003ffff]+)"
)
_DIGITS = re.compile(r"[0-9]+")
_SORTABLE = re.compile(r"\s*(-?)((?:[0-9]+(?:\.[0-9]+)?)?)([½¼¾]?)")
_FRACTIONS = {"½": 0.5, "¼": 0.25, "¾": 0.75}
# Full-width forms narrowed and underscores as spaces.
_PLAIN = str.maketrans(
    {code: code - 0xFEE0 for code in range(0xFF01, 0xFF5F)} | {0x3000: " ", ord("_"): " "}
)
_COLUMNS = {
    "series": ("Series",),
    "title": ("Title",),
    "number": ("Number",),
    "publisher": ("Publisher", "Imprint"),
    "creators": (
        "Writer",
        "Penciller",
        "Inker",
        "Colorist",
        "Letterer",
        "CoverArtist",
        "Editor",
        "Translator",
    ),
    "characters": ("Characters", "Teams", "MainCharacterOrTeam"),
    "tags": ("Tags", "Genre"),
}
_SEARCH_COLUMNS = (*_COLUMNS, "filename")


def _fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", unicodedata.normalize("NFKD", text).casefold())
    return unicodedata.normalize("NFC", _ACCENTS.sub("", decomposed))


def _stem(relative_path: str) -> str:
    name = _NO_FILE.sub("", relative_path).rpartition("/")[2]
    stem, dot, extension = name.rpartition(".")
    return stem if dot and stem and len(extension) <= 3 else name


def _search_document(fields: dict[str, str], path: str) -> tuple[dict[str, str], str]:
    texts = {
        column: _fold(" ".join(fields[name] for name in names if name in fields))
        for column, names in _COLUMNS.items()
    }
    texts["filename"] = _fold(_stem(path))
    columns = {column: _UNSPACED.sub(r" \1 ", text).rstrip() for column, text in texts.items()}
    return columns, "\n".join(text for text in texts.values() if text)


def _number_sort_key(number: str | None) -> float:
    match = _SORTABLE.match((number or "").translate(_PLAIN))
    if match is None or not (match[2] or match[3]):
        return float("inf")
    value = float(match[2] or 0) + _FRACTIONS.get(match[3], 0)
    return -value if match[1] else value


def _sort_keys(fields: dict[str, str], path: str) -> tuple[str | None, str]:
    title = fields.get("Title") or _stem(path)
    padded = _DIGITS.sub(lambda digits: digits[0].lstrip("0").zfill(10), _fold(title))
    return _fold(fields.get("Series", "")) or None, padded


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
        series, title = _sort_keys(fields[comic_id], path)
        columns, text = _search_document(fields[comic_id], path)
        keys.append({"id": comic_id, "series": series, "title": title})
        words.append({"id": comic_id, **columns})
        unspaced.append({"id": comic_id, "text": text})
    connection.execute(sa.text("DELETE FROM comic_search"))
    if not keys:
        return
    connection.execute(
        sa.text("UPDATE comic SET series_sort = :series, title_sort = :title WHERE id = :id"), keys
    )
    names = ", ".join(_SEARCH_COLUMNS)
    values = ", ".join(f":{name}" for name in _SEARCH_COLUMNS)
    connection.execute(
        sa.text(f"INSERT INTO comic_search (rowid, {names}) VALUES (:id, {values})"), words
    )
    connection.execute(
        sa.text("INSERT INTO comic_search_trigram (rowid, text) VALUES (:id, :text)"), unspaced
    )
