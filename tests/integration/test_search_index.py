"""What the search index repository does. There is only SQLite's, as search depends on it."""

from typing import Any

import pytest
from sqlalchemy import Engine, event, text

from tankobox.domain.comic import ComicFormat, LibraryType, Source
from tankobox.domain.search import search_document
from tankobox.infrastructure.db import session_factory, upgrade, write_transaction
from tankobox.infrastructure.tables import Comic, ComicField, Library
from tankobox.infrastructure.unit_of_work import SqliteUnitOfWork

# More than one query's worth of ids.
COMICS = 1001


@pytest.fixture
def uow(engine: Engine) -> SqliteUnitOfWork:
    upgrade(engine)
    with write_transaction(session_factory(engine)) as session:
        session.add(Library(id=1, name="L", type=LibraryType.COMICS, root_path=""))
        session.flush()
        session.add(
            Comic(
                id=1,
                library_id=1,
                relative_path="a/b.cbz",
                disk_path="a/b.cbz",
                format=ComicFormat.CBZ,
                size=1,
                mtime_ns=1,
            )
        )
        session.flush()
        for name, value in [("Series", "Saga"), ("Writer", "冨樫"), ("Summary", "Unsearched")]:
            session.add(ComicField(comic_id=1, name=name, value=value, source=Source.FILE))
    return SqliteUnitOfWork(session_factory(engine))


def indexed(engine: Engine, table: str, column: str) -> list[tuple[int, str]]:
    with engine.connect() as connection:
        rows = connection.execute(text(f"SELECT rowid, {column} FROM {table} ORDER BY rowid"))
        return [(rowid, value) for rowid, value in rows]


def test_what_a_comic_is_indexed_from(uow: SqliteUnitOfWork) -> None:
    with uow.read() as repos:
        assert repos.search_index.source(1) == ("a/b.cbz", {"Series": "Saga", "Writer": "冨樫"})
        assert repos.search_index.source(2) is None


def test_what_is_written_replaces_what_was(uow: SqliteUnitOfWork, engine: Engine) -> None:
    for series in ("Before", "After"):
        with uow.write() as repos:
            repos.search_index.write({1: search_document({"Series": series}, "a.cbz")})

    assert indexed(engine, "comic_search", "series") == [(1, "after")]
    assert indexed(engine, "comic_search_trigram", "text") == [(1, "after\na")]


def test_only_what_has_changed_is_written(uow: SqliteUnitOfWork, engine: Engine) -> None:
    documents = {i: search_document({"Series": "Saga"}, f"{i}.cbz") for i in range(1, COMICS + 1)}
    with uow.write() as repos:
        repos.search_index.write(documents)
    statements: list[tuple[str, int]] = []

    def record(
        connection: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool
    ) -> None:
        statements.append((statement.split()[0], len(parameters) if many else 1))

    event.listen(engine, "before_cursor_execute", record)
    with uow.write() as repos:
        repos.search_index.write(documents)
    assert {kind for kind, _ in statements} == {"BEGIN", "SELECT"}
    statements.clear()

    with uow.write() as repos:
        repos.search_index.write(documents | {COMICS: search_document({}, "new.cbz")})

    assert [(kind, rows) for kind, rows in statements if kind in ("DELETE", "INSERT")] == [
        ("DELETE", 1),
        ("DELETE", 1),
        ("INSERT", 1),
        ("INSERT", 1),
    ]
    assert len(indexed(engine, "comic_search", "filename")) == COMICS
