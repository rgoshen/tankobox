"""A title sorts by what is shown: its own, or else the series and place, or else the file.

Revision ID: 0012
Revises: 0011
"""

import re
import struct
import unicodedata
from collections import defaultdict

import sqlalchemy as sa
from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None

# What follows is a copy of the rules of ``domain/search.py`` as they were for this revision, so
# that the code can change without changing what an upgrade from 0011 does.
_NO_FILE = re.compile(r"\A/[0-9]+/")
_ACCENTS = re.compile(r"[\u0300-\u036f\u1ab0-\u1aff\u1dc0-\u1dff\u20d0-\u20ff\ufe20-\ufe2f]")
_DIGITS = re.compile(r"[0-9]+")
_SORTABLE = re.compile(r"\s*(-?)((?:[0-9]+(?:\.[0-9]+)?)?)([½¼¾]?)")
_FRACTIONS = {"½": 0.5, "¼": 0.25, "¾": 0.75}
# Full-width forms narrowed and underscores as spaces.
_PLAIN = str.maketrans(
    {code: code - 0xFEE0 for code in range(0xFF01, 0xFF5F)} | {0x3000: " ", ord("_"): " "}
)


def _padded(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", unicodedata.normalize("NFKD", text).casefold())
    folded = unicodedata.normalize("NFC", _ACCENTS.sub("", decomposed))
    return _DIGITS.sub(lambda digits: digits[0].lstrip("0").zfill(10), folded)


def _file_key(relative_path: str) -> str:
    name = _NO_FILE.sub("", relative_path).rpartition("/")[2]
    stem, dot, extension = name.rpartition(".")
    stem = stem if dot and stem and len(extension) <= 3 else name
    return f"{_padded(stem)}\x01{_padded(name)}"


def _ordered(number: str | None) -> str:
    match = _SORTABLE.match((number or "").translate(_PLAIN))
    if match is None or not (match[2] or match[3]):
        value = float("inf")
    else:
        value = float(match[2] or 0) + _FRACTIONS.get(match[3], 0)
        value = -value if match[1] else value
    bits = int.from_bytes(struct.pack(">d", value + 0.0))
    return f"{bits ^ (2**64 - 1) if bits >> 63 else bits | 1 << 63:016x}"


def _title_key(fields: dict[str, str], path: str) -> str:
    if title := fields.get("Title"):
        return _padded(title)
    file = _file_key(path)
    if not (series := fields.get("Series")):
        return file
    volume, number = (
        f"{_ordered(fields.get(name))}{_padded(fields.get(name, ''))}"
        for name in ("Volume", "Number")
    )
    return f"{_padded(series)}\x01{volume}\x01{number}\x01{file}"


def upgrade() -> None:
    connection = op.get_bind()
    fields: defaultdict[int, dict[str, str]] = defaultdict(dict)
    for comic_id, name, value in connection.execute(
        sa.text(
            "SELECT comic_id, name, value FROM comic_field"
            " WHERE name IN ('Title', 'Series', 'Volume', 'Number')"
        )
    ):
        fields[comic_id][name] = value
    keys = [
        {"id": comic_id, "key": _title_key(fields[comic_id], path)}
        for comic_id, path in connection.execute(sa.text("SELECT id, relative_path FROM comic"))
    ]
    if keys:
        connection.execute(sa.text("UPDATE comic SET title_sort = :key WHERE id = :id"), keys)
