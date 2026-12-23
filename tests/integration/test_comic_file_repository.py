"""What is found of a comic's file, to draw from it."""

from datetime import UTC, datetime

import pytest
from sqlalchemy import Engine

from tankobox.application.ports.folders import LibraryLocation
from tankobox.application.ports.images import ComicFile
from tankobox.domain.comic import ComicFormat, FileStatus, LibraryStatus, LibraryType
from tankobox.infrastructure.db import session_factory, upgrade, write_transaction
from tankobox.infrastructure.tables import Comic, Library
from tankobox.infrastructure.unit_of_work import SqliteUnitOfWork


@pytest.fixture
def uow(engine: Engine) -> SqliteUnitOfWork:
    upgrade(engine)
    with write_transaction(session_factory(engine)) as session:
        for library_id, status in [(1, LibraryStatus.ONLINE), (2, LibraryStatus.OFFLINE)]:
            session.add(
                Library(
                    id=library_id,
                    name=f"L{library_id}",
                    type=LibraryType.COMICS,
                    root_path=f"in/{library_id}",
                    status=status,
                )
            )
            session.flush()
            session.add(
                Comic(
                    id=library_id * 10,
                    library_id=library_id,
                    relative_path="nfc.cbz",
                    disk_path="on disk.cbz",
                    format=ComicFormat.CBZ,
                    size=3,
                    mtime_ns=4,
                    page_count=None if library_id == 2 else 9,
                    fingerprint=None if library_id == 2 else "v1:ab",
                    file_status=FileStatus.MISSING if library_id == 2 else FileStatus.PRESENT,
                    added_at=datetime(2026, 1, 1, tzinfo=UTC),
                    series_sort="",
                    number_sort=0,
                )
            )
    return SqliteUnitOfWork(session_factory(engine))


def test_a_comic_is_found_with_where_its_file_is(uow: SqliteUnitOfWork) -> None:
    with uow.read() as repos:
        found = repos.comic_files.find(10)
        other = repos.comic_files.find(20)

    assert found == ComicFile(
        10,
        1,
        "on disk.cbz",
        "v1:ab",
        9,
        3,
        4,
        FileStatus.PRESENT,
        False,
        LibraryLocation("local", "in/1"),
    )
    assert other == ComicFile(
        20,
        2,
        "on disk.cbz",
        None,
        None,
        3,
        4,
        FileStatus.MISSING,
        True,
        LibraryLocation("local", "in/2"),
    )


def test_there_is_no_file_for_an_unknown_comic(uow: SqliteUnitOfWork) -> None:
    with uow.read() as repos:
        assert repos.comic_files.find(3) is None
