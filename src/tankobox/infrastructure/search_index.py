"""The FTS5 search tables. Every method works in the caller's transaction."""

from collections.abc import Iterable, Mapping, Sequence

from sqlalchemy import ColumnElement, bindparam, column, select, table, text
from sqlalchemy.orm import Session

from tankobox.domain.search import SEARCH_COLUMNS, SEARCHED_FIELDS, Document, parse_query
from tankobox.infrastructure.tables import Comic, ComicField

_COLUMNS = ", ".join(SEARCH_COLUMNS)
_INSERT_WORDS = text(
    f"INSERT INTO comic_search (rowid, {_COLUMNS})"
    f" VALUES (:id, {', '.join(f':{name}' for name in SEARCH_COLUMNS)})"
)
_INSERT_UNSPACED = text("INSERT INTO comic_search_trigram (rowid, text) VALUES (:id, :text)")
_DELETE_WORDS = text("DELETE FROM comic_search WHERE rowid = :id")
_DELETE_UNSPACED = text("DELETE FROM comic_search_trigram WHERE rowid = :id")
_STORED_WORDS = text(f"SELECT rowid, {_COLUMNS} FROM comic_search WHERE rowid IN :ids").bindparams(
    bindparam("ids", expanding=True)
)
_STORED_UNSPACED = text(
    "SELECT rowid, text FROM comic_search_trigram WHERE rowid IN :ids"
).bindparams(bindparam("ids", expanding=True))
_UNSPACED = table("comic_search_trigram", column("rowid"), column("text"))
# The trigram index only takes terms this long; shorter ones are looked for in every text.
_TRIGRAM = 3
# Ids in one query.
_CHUNK = 500


def stored_fields(
    session: Session, ids: Sequence[int], names: Iterable[str]
) -> dict[int, dict[str, str]]:
    """These comics' values of the named fields."""
    fields: dict[int, dict[str, str]] = {comic_id: {} for comic_id in ids}
    query = select(ComicField.comic_id, ComicField.name, ComicField.value).where(
        ComicField.comic_id.in_(ids), ComicField.name.in_(names)
    )
    for comic_id, name, value in session.execute(query):
        fields[comic_id][name] = value
    return fields


def search_conditions(q: str) -> list[ColumnElement[bool]]:
    """What a comic must meet to be found by ``q``."""
    terms = parse_query(q)
    matches = []
    if terms.words:
        # Quoted, so that nothing typed is read as FTS5's own syntax. No word holds a quote.
        matches.append(("comic_search", " ".join(f'"{word}"*' for word in terms.words)))
    if long := [term for term in terms.unspaced if len(term) >= _TRIGRAM]:
        matches.append(("comic_search_trigram", " ".join(f'"{term}"' for term in long)))
    conditions: list[ColumnElement[bool]] = [
        Comic.id.in_(
            text(f"SELECT rowid FROM {name} WHERE {name} MATCH :{name}")
            .bindparams(**{name: match})
            .columns(column("rowid"))
        )
        for name, match in matches
    ]
    conditions += [
        Comic.id.in_(
            select(_UNSPACED.c.rowid).where(_UNSPACED.c.text.contains(term, autoescape=True))
        )
        for term in terms.unspaced
        if len(term) < _TRIGRAM
    ]
    # Something was asked for, but nothing that can be looked for.
    return conditions or [Comic.id.is_(None)]


class SqliteSearchIndex:
    def __init__(self, session: Session) -> None:
        self._session = session

    def source(self, comic_id: int) -> tuple[str, Mapping[str, str]] | None:
        path = self._session.scalar(select(Comic.relative_path).where(Comic.id == comic_id))
        if path is None:
            return None
        return path, stored_fields(self._session, [comic_id], SEARCHED_FIELDS)[comic_id]

    def write(self, documents: Mapping[int, Document]) -> None:
        ids = list(documents)
        stored: dict[int, tuple[object, ...]] = {}
        for start in range(0, len(ids), _CHUNK):
            chunk = {"ids": ids[start : start + _CHUNK]}
            texts = {row.rowid: row.text for row in self._session.execute(_STORED_UNSPACED, chunk)}
            for comic_id, *columns in self._session.execute(_STORED_WORDS, chunk):
                stored[comic_id] = (*columns, texts.get(comic_id))
        changed = [
            (comic_id, words, unspaced)
            for comic_id, (words, unspaced) in documents.items()
            if stored.get(comic_id) != (*(words[name] for name in SEARCH_COLUMNS), unspaced)
        ]
        if not changed:
            return
        removed = [{"id": comic_id} for comic_id, _, _ in changed]
        self._session.execute(_DELETE_WORDS, removed)
        self._session.execute(_DELETE_UNSPACED, removed)
        self._session.execute(_INSERT_WORDS, [{"id": i, **words} for i, words, _ in changed])
        self._session.execute(_INSERT_UNSPACED, [{"id": i, "text": t} for i, _, t in changed])
