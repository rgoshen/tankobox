"""What the scanner's repository keeps and gives back. There is only SQLite's, as the order of
its writes and its lock depend on it.

What a scan makes of it is tested in ``test_scanning.py``.
"""

from dataclasses import replace
from datetime import UTC, datetime

import pytest
from sqlalchemy import Engine, select

from tankobox.application.ports.folders import LibraryLocation
from tankobox.application.ports.scanning import (
    FileContent,
    KnownRecord,
    Metadata,
    ScannedLibrary,
    StoredComic,
)
from tankobox.domain.comic import ComicFormat, FileStatus, LibraryStatus, LibraryType, Source
from tankobox.domain.merge import FieldValue
from tankobox.domain.scan_plan import KnownComic
from tankobox.infrastructure.db import session_factory, upgrade, write_transaction
from tankobox.infrastructure.tables import Comic, ComicField, ComicRead, Library, ReadingProgress
from tankobox.infrastructure.unit_of_work import SqliteUnitOfWork

FILE = FileContent(
    "a.cbz", "a on disk.cbz", ComicFormat.CBZ, 3, 4, 9, "v1:ab", FileStatus.PRESENT, None
)


@pytest.fixture
def uow(engine: Engine) -> SqliteUnitOfWork:
    """A comics library and a manga library, both empty."""
    upgrade(engine)
    with write_transaction(session_factory(engine)) as session:
        for library_id, kind in [(1, LibraryType.COMICS), (2, LibraryType.MANGA)]:
            session.add(
                Library(
                    id=library_id,
                    name=f"L{library_id}",
                    type=kind,
                    root_path=f"in/{library_id}",
                    waiting_ids=[5],
                    approved_ids=[6],
                    unread_files={"x.cbz": [1, 2]},
                )
            )
    return SqliteUnitOfWork(session_factory(engine))


def test_approving_the_waiting_keeps_the_approvals_already_there(
    uow: SqliteUnitOfWork, engine: Engine
) -> None:
    # The fixture's library waits on 5 and already holds the approval of 6: a
    # confirmation must add to the approvals, not replace them.
    with write_transaction(session_factory(engine)) as session:
        session.get_one(Library, 1).pending_missing = 1
    with uow.write() as repos:
        assert repos.libraries.approve_waiting(1)
    with session_factory(engine)() as session:
        assert sorted(session.get_one(Library, 1).approved_ids) == [5, 6]


def rows(engine: Engine) -> dict[int, Comic]:
    with session_factory(engine)() as session:
        return {comic.id: comic for comic in session.scalars(select(Comic))}


def add(uow: SqliteUnitOfWork, *paths: str, library_id: int = 1) -> list[int]:
    with uow.write() as repos:
        return [
            repos.scans.add(library_id, replace(FILE, relative_path=path, disk_path=path))
            for path in paths
        ]


def test_the_libraries_and_what_a_scan_needs_of_one(uow: SqliteUnitOfWork) -> None:
    with uow.read() as repos:
        assert repos.scans.library_ids() == [1, 2]
        assert repos.scans.library(3) is None
        assert repos.scans.library(1) == ScannedLibrary(
            "L1",
            LibraryType.COMICS,
            LibraryLocation("local", "in/1"),
            {"x.cbz": [1, 2]},
            [5],
            [6],
            False,
        )


def test_a_new_comic_is_added_and_then_known(uow: SqliteUnitOfWork) -> None:
    (comic_id,) = add(uow, "a.cbz")
    add(uow, "elsewhere.cbz", library_id=2)

    with uow.read() as repos:
        assert repos.scans.known(1) == [
            KnownRecord(
                KnownComic(comic_id, "a.cbz", "a.cbz", 3, 4, FileStatus.PRESENT), "v1:ab", None
            )
        ]
        assert repos.scans.existing([comic_id, 99]) == {comic_id}
        assert repos.scans.comics([comic_id, 99]) == {
            comic_id: StoredComic(comic_id, "a.cbz", "v1:ab", None, {})
        }


def test_what_a_comic_is_described_by_replaces_what_it_had(
    uow: SqliteUnitOfWork, engine: Engine
) -> None:
    first = {
        "Series": FieldValue("Saga", Source.FILE),
        "Writer": FieldValue("W", Source.USER, locked=True),
    }
    second = {"Series": FieldValue("Other", Source.FILENAME)}
    with uow.write() as repos:
        comic_id = repos.scans.add(1, FILE)
        repos.scans.describe(
            comic_id, Metadata(LibraryType.COMICS, first, "saga", 1.0, 2.0, "title")
        )
    with uow.write() as repos:
        assert repos.scans.fields([comic_id, 99]) == {comic_id: first}
        assert repos.scans.comics([comic_id])[comic_id].fields == first
        repos.scans.describe(comic_id, Metadata(LibraryType.MANGA, second, None, 3.0, 4.0, "t"))

    with uow.read() as repos:
        assert repos.scans.fields([comic_id]) == {comic_id: second}
        assert repos.scans.typed_otherwise(1, LibraryType.MANGA) == []
        assert repos.scans.typed_otherwise(1, LibraryType.COMICS) == [comic_id]
    row = rows(engine)[comic_id]
    assert (row.series_sort, row.volume_sort, row.number_sort, row.title_sort) == (
        None,
        3.0,
        4.0,
        "t",
    )


def test_a_comic_takes_new_content_or_keeps_all_but_its_file_when_damaged(
    uow: SqliteUnitOfWork, engine: Engine
) -> None:
    one, two = add(uow, "one.cbz", "two.cbz")
    with uow.write() as repos:
        repos.scans.comics([one, two])
        repos.scans.replace_content(one, replace(FILE, relative_path="new.cbz", size=30))
        repos.scans.mark_damaged(two, "Two.cbz", 7, 8, "Not readable.")

    after = rows(engine)
    assert (after[one].relative_path, after[one].disk_path, after[one].size) == (
        "new.cbz",
        "a on disk.cbz",
        30,
    )
    damaged = after[two]
    assert (damaged.relative_path, damaged.disk_path, damaged.size, damaged.mtime_ns) == (
        "two.cbz",
        "Two.cbz",
        7,
        8,
    )
    assert (damaged.file_status, damaged.status_reason, damaged.fingerprint) == (
        FileStatus.UNREADABLE,
        "Not readable.",
        "v1:ab",
    )


def test_paths_are_free_as_soon_as_comics_are_moved_aside(
    uow: SqliteUnitOfWork, engine: Engine
) -> None:
    one, two = add(uow, "one.cbz", "two.cbz")
    with uow.write() as repos:
        repos.scans.move_aside([one, 99], lambda comic_id, path: f"/{comic_id}/{path}")
        # The path can be taken at once.
        new = repos.scans.add(1, replace(FILE, relative_path="one.cbz"))

    after = rows(engine)
    assert (after[one].relative_path, after[one].disk_path) == (f"/{one}/one.cbz",) * 2
    assert after[new].relative_path == "one.cbz"
    assert after[two].relative_path == "two.cbz"


def test_a_removed_comic_leaves_its_path_free(uow: SqliteUnitOfWork, engine: Engine) -> None:
    (one,) = add(uow, "one.cbz")
    with uow.write() as repos:
        repos.scans.remove(one)
        repos.scans.remove(99)
        repos.scans.move_aside([], lambda comic_id, path: path)
        new = repos.scans.add(1, replace(FILE, relative_path="one.cbz"))

    assert list(rows(engine)) == [new]


def test_which_comics_have_progress_or_values_from_the_sources_asked_of(
    uow: SqliteUnitOfWork, engine: Engine
) -> None:
    read, edited, named, bare, finished = add(uow, "r.cbz", "e.cbz", "n.cbz", "b.cbz", "f.cbz")
    with session_factory(engine).begin() as session:
        session.add(ComicRead(comic_id=finished, read_at=datetime.now(UTC)))
        session.add(ReadingProgress(comic_id=read, last_read_at=datetime.now(UTC)))
        for comic_id, source in [(edited, Source.USER), (named, Source.FILENAME)]:
            session.add(ComicField(comic_id=comic_id, name="Title", value="T", source=source))

    with uow.read() as repos:
        ids = [read, edited, named, bare, finished]
        kept = repos.scans.with_progress_or_values_from(ids, [Source.USER])

    assert kept == {read, edited, finished}


def test_disk_names_and_missing_comics_are_recorded(uow: SqliteUnitOfWork, engine: Engine) -> None:
    one, two = add(uow, "one.cbz", "two.cbz")
    with uow.write() as repos:
        repos.scans.record_disk_names({two: "Two.cbz"})
        repos.scans.mark_missing([one])
        repos.scans.set_status(1, LibraryStatus.OFFLINE)

    after = rows(engine)
    assert (after[one].file_status, after[two].file_status) == (
        FileStatus.MISSING,
        FileStatus.PRESENT,
    )
    assert after[two].disk_path == "Two.cbz"
    with session_factory(engine)() as session:
        assert session.get_one(Library, 1).status is LibraryStatus.OFFLINE


def test_a_finished_scan_ends_the_approval_and_keeps_what_it_asks_and_could_not_read(
    uow: SqliteUnitOfWork, engine: Engine
) -> None:
    with uow.write() as repos:
        repos.scans.record_scan(1, [7, 8], {"y.cbz": [3, 4]}, settled=False, kept=[6])

    with session_factory(engine)() as session:
        library = session.get_one(Library, 1)
        assert (library.waiting_ids, library.pending_missing) == ([7, 8], 2)
        assert (library.approved_ids, library.unread_files) == ([], {"y.cbz": [3, 4]})


def test_only_a_settled_scan_clears_the_just_moved_mark(
    uow: SqliteUnitOfWork, engine: Engine
) -> None:
    for settled in (False, True):
        with write_transaction(session_factory(engine)) as session:
            session.get_one(Library, 1).just_moved = True
        with uow.write() as repos:
            repos.scans.record_scan(1, [], {}, settled=settled, kept=[])
        with session_factory(engine)() as session:
            assert session.get_one(Library, 1).just_moved is not settled


def test_while_the_mark_is_up_an_unsettled_scan_keeps_the_approvals_it_could_not_use(
    uow: SqliteUnitOfWork, engine: Engine
) -> None:
    for settled, expected in [(False, [6]), (True, [])]:
        with write_transaction(session_factory(engine)) as session:
            library = session.get_one(Library, 1)
            library.just_moved = True
            library.approved_ids = [6]
        with uow.write() as repos:
            repos.scans.record_scan(1, [], {}, settled=settled, kept=[6])
        with session_factory(engine)() as session:
            assert session.get_one(Library, 1).approved_ids == expected


def test_add_many_writes_each_new_comic_and_gives_its_id_back(
    uow: SqliteUnitOfWork, engine: Engine
) -> None:
    contents = [
        replace(FILE, relative_path=name, disk_path=name, fingerprint=fp)
        for name, fp in [("a.cbz", "v1:a"), ("b.cbz", "v1:b"), ("c.cbz", "v1:c")]
    ]
    with uow.write() as repos:
        ids = repos.scans.add_many(1, contents)
    assert len(set(ids)) == 3
    with session_factory(engine)() as session:
        rows = session.scalars(select(Comic).order_by(Comic.id)).all()
    assert [(row.relative_path, row.fingerprint) for row in rows] == [
        ("a.cbz", "v1:a"),
        ("b.cbz", "v1:b"),
        ("c.cbz", "v1:c"),
    ]


def test_the_fingerprints_of_every_librarys_comics_are_listed(uow: SqliteUnitOfWork) -> None:
    with uow.write() as repos:
        gone, _shared = [
            repos.scans.add(1, replace(FILE, relative_path=name, fingerprint=fingerprint))
            for name, fingerprint in [("gone.cbz", "v1:ab"), ("shared.cbz", "v1:cd")]
        ]
        repos.scans.add(2, replace(FILE, fingerprint="v1:cd"))
        repos.scans.add(2, replace(FILE, relative_path="unread.cbz", fingerprint=None))
        repos.scans.mark_missing([gone])

    with uow.read() as repos:
        assert repos.scans.fingerprints() == {"v1:ab", "v1:cd"}
