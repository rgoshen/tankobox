"""What the catalogue repository does. There is only SQLite's, as search and order depend on it.

What the API answers with it is tested in ``test_catalog_api.py``.
"""

from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import Engine, func, select
from sqlalchemy.exc import IntegrityError

from tankobox.application.ports.catalog import ReadingState, Removal, SeriesGroup, StoredField
from tankobox.domain.browsing import (
    Filters,
    Order,
    ProgressRecord,
    Read,
    Sort,
    SortBy,
    Taken,
)
from tankobox.domain.comic import ComicFormat, FileStatus, LibraryType, Source
from tankobox.infrastructure.db import session_factory, upgrade, write_transaction
from tankobox.infrastructure.tables import Comic, ComicField, ComicRead, Library
from tankobox.infrastructure.unit_of_work import SqliteUnitOfWork

NOW = datetime(2026, 1, 1, tzinfo=UTC)
RECORD = ProgressRecord(2, False, NOW, "tab", 1, NOW)
BY_SERIES = [SortBy(Sort.SERIES, Order.ASC)]


@pytest.fixture
def uow(engine: Engine) -> SqliteUnitOfWork:
    """Two comics of the series "Saga" in a manga library, the second one missing."""
    upgrade(engine)
    with write_transaction(session_factory(engine)) as session:
        session.add(Library(id=1, name="L", type=LibraryType.MANGA, root_path=""))
        session.flush()
        for comic_id, status in [(1, FileStatus.PRESENT), (2, FileStatus.MISSING)]:
            session.add(
                Comic(
                    id=comic_id,
                    library_id=1,
                    relative_path=f"{comic_id}.cbz",
                    disk_path=f"{comic_id}.cbz",
                    format=ComicFormat.CBZ,
                    size=3,
                    mtime_ns=4,
                    page_count=9,
                    fingerprint=f"print{comic_id}",
                    file_status=status,
                    added_at=NOW,
                    series_sort="saga",
                    number_sort=comic_id,
                )
            )
            session.flush()
            for name, value in [("Writer", "W"), ("Series", "Saga")]:
                session.add(
                    ComicField(comic_id=comic_id, name=name, value=value, source=Source.FILE)
                )
    return SqliteUnitOfWork(session_factory(engine))


def test_matching_comics_are_counted_and_listed_with_what_is_kept(uow: SqliteUnitOfWork) -> None:
    with uow.read() as repos:
        assert repos.catalog.count(Filters()) == 2
        (comic,) = repos.catalog.matching(Filters(), BY_SERIES, 0, 1, ("Series",))

    assert (comic.id, comic.library_type, comic.progress) == (1, LibraryType.MANGA, None)
    assert comic.fields == {"Series": "Saga"}


def test_series_are_grouped_under_their_most_common_spelling(uow: SqliteUnitOfWork) -> None:
    with uow.read() as repos:
        assert repos.catalog.series(Filters(library=1), 0, 5) == (
            1,
            [SeriesGroup("Saga", 2, 2, 1, "print1")],
        )


def test_one_comic_is_found_with_its_fields_in_order_of_name(uow: SqliteUnitOfWork) -> None:
    with uow.read() as repos:
        comic = repos.catalog.find(1)
        assert repos.catalog.find(3) is None

    assert comic is not None
    assert (comic.library_type, comic.mtime_ns, comic.added_at) == (LibraryType.MANGA, 4, NOW)
    assert comic.fields == [
        StoredField("Series", "Saga", Source.FILE, False),
        StoredField("Writer", "W", Source.FILE, False),
    ]


def never(stored: ProgressRecord | None, pages: int | None, counted: bool) -> Taken | None:
    raise AssertionError("there is no comic to ask about")


def apply(
    uow: SqliteUnitOfWork, taken: Taken | None, key: str | None = None
) -> ReadingState | None:
    with uow.write() as repos:
        return repos.catalog.change_progress(1, key, lambda *_: taken)


def test_the_rule_is_given_what_is_stored_and_decides_what_is_kept(uow: SqliteUnitOfWork) -> None:
    asked: list[tuple[ProgressRecord | None, int | None, bool]] = []
    newer = ProgressRecord(8, True, NOW, None, None, NOW, True)

    def keep(taken: Taken | None) -> ReadingState | None:
        def rule(stored: ProgressRecord | None, pages: int | None, counted: bool) -> Taken | None:
            asked.append((stored, pages, counted))
            return taken

        with uow.write() as repos:
            return repos.catalog.change_progress(1, "r", rule)

    states = [keep(Taken(RECORD, None)), keep(None), keep(Taken(newer, Read(NOW, "r"))), keep(None)]

    assert asked == [(None, 9, False), (RECORD, 9, False), (RECORD, 9, False), (newer, 9, True)]
    assert states == [ReadingState(r, 9) for r in (RECORD, RECORD, newer, newer)]
    with uow.read() as repos:
        comic = repos.catalog.find(1)
    assert comic is not None and (comic.progress, comic.reads) == (newer, [NOW])


def test_reads_are_listed_newest_first_and_go_with_their_comic(
    uow: SqliteUnitOfWork, engine: Engine
) -> None:
    earlier = NOW - timedelta(days=3)
    apply(uow, Taken(RECORD, Read(earlier, "a")))
    apply(uow, Taken(RECORD, Read(NOW, None)))
    apply(uow, Taken(RECORD, Read(NOW, None)))

    with uow.write() as repos:
        comic = repos.catalog.find(1)
        assert comic is not None and comic.reads == [NOW, NOW, earlier]
        repos.scans.remove(1)
    with session_factory(engine)() as session:
        assert session.scalar(select(func.count()).select_from(ComicRead)) == 0


def test_listed_comics_carry_how_often_they_were_read(uow: SqliteUnitOfWork) -> None:
    for reading in ("a", "b"):
        apply(uow, Taken(RECORD, Read(NOW, reading)))

    with uow.read() as repos:
        listed = repos.catalog.matching(Filters(), BY_SERIES, 0, 5, ())

    assert [(comic.id, comic.read_count) for comic in listed] == [(1, 2), (2, 0)]


def test_the_progress_and_the_read_are_stored_together_or_not_at_all(
    uow: SqliteUnitOfWork,
) -> None:
    apply(uow, Taken(RECORD, Read(NOW, "r")))

    # A second read of the same reading, which the database refuses.
    with pytest.raises(IntegrityError):
        apply(uow, Taken(ProgressRecord(8, True, NOW, None, None), Read(NOW, "r")))

    with uow.read() as repos:
        comic = repos.catalog.find(1)
    assert comic is not None and (comic.progress, comic.reads) == (RECORD, [NOW])


def test_nothing_is_stored_if_the_rule_raises(uow: SqliteUnitOfWork) -> None:
    def fail(stored: ProgressRecord | None, pages: int | None, counted: bool) -> Taken | None:
        raise RuntimeError("the rule failed")

    with pytest.raises(RuntimeError), uow.write() as repos:
        repos.catalog.change_progress(1, None, fail)

    with uow.read() as repos:
        comic = repos.catalog.find(1)
    assert comic is not None and comic.progress is None


def test_there_is_no_progress_for_an_unknown_comic(uow: SqliteUnitOfWork) -> None:
    with uow.write() as repos:
        assert repos.catalog.change_progress(3, None, never) is None


def test_only_a_missing_comic_is_removed(uow: SqliteUnitOfWork) -> None:
    with uow.write() as repos:
        assert repos.catalog.remove_if_missing(1) is Removal.NOT_MISSING
        assert repos.catalog.remove_if_missing(3) is Removal.NOT_FOUND
        assert repos.catalog.remove_if_missing(2) is Removal.REMOVED

    with uow.read() as repos:
        assert repos.catalog.count(Filters()) == 1
