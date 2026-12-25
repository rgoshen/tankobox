"""What the library repository does, run against SQLite and the in-memory version."""

from dataclasses import dataclass, replace

import pytest
from sqlalchemy import Engine

from memory_uow import MemoryUnitOfWork
from tankobox.application.ports.folders import LibraryLocation, WriteAccess
from tankobox.application.ports.libraries import (
    LibraryInfo,
    LibraryRepositories,
    LocalLibrary,
    NewLibrary,
)
from tankobox.application.ports.unit_of_work import UnitOfWork
from tankobox.domain.comic import ComicFormat, FileStatus, LibraryStatus, LibraryType
from tankobox.infrastructure.db import session_factory, write_transaction
from tankobox.infrastructure.tables import Comic, Library

Uow = UnitOfWork[LibraryRepositories]


def add(uow: Uow, name: str = "Comics", path: str = "comics") -> int:
    with uow.write() as repos:
        return repos.libraries.add(NewLibrary(name, LibraryType.COMICS, path, True, None))


def find(uow: Uow, library_id: int) -> LibraryInfo | None:
    with uow.read() as repos:
        return repos.libraries.find(library_id)


@dataclass
class Scanned:
    """What a scan leaves behind. It is not behind the ports, so each version has its own way."""

    uow: Uow
    engine: Engine | None

    def comics(self, library_id: int, *statuses: FileStatus) -> None:
        if isinstance(self.uow, MemoryUnitOfWork):
            self.uow.committed.libraries[library_id].comics.extend(statuses)
            return
        assert self.engine is not None
        with write_transaction(session_factory(self.engine)) as session:
            for number, status in enumerate(statuses):
                path = f"{number}.cbz"
                session.add(
                    Comic(
                        library_id=library_id,
                        relative_path=path,
                        disk_path=path,
                        format=ComicFormat.CBZ,
                        size=1,
                        mtime_ns=1,
                        file_status=status,
                    )
                )

    def waiting(self, library_id: int, ids: list[int]) -> None:
        if isinstance(self.uow, MemoryUnitOfWork):
            library = self.uow.committed.libraries[library_id]
            library.waiting_ids, library.pending_missing = ids, len(ids)
            return
        assert self.engine is not None
        with write_transaction(session_factory(self.engine)) as session:
            row = session.get_one(Library, library_id)
            row.waiting_ids, row.pending_missing = ids, len(ids)

    def gone_offline(self, library_id: int) -> None:
        if isinstance(self.uow, MemoryUnitOfWork):
            self.uow.committed.libraries[library_id].status = LibraryStatus.OFFLINE
            return
        assert self.engine is not None
        with write_transaction(session_factory(self.engine)) as session:
            session.get_one(Library, library_id).status = LibraryStatus.OFFLINE

    def approved(self, library_id: int) -> list[int]:
        if isinstance(self.uow, MemoryUnitOfWork):
            return self.uow.committed.libraries[library_id].approved_ids
        assert self.engine is not None
        with session_factory(self.engine)() as session:
            return session.get_one(Library, library_id).approved_ids


@pytest.fixture
def scanned(uow: Uow, request: pytest.FixtureRequest) -> Scanned:
    in_memory = isinstance(uow, MemoryUnitOfWork)
    return Scanned(uow, None if in_memory else request.getfixturevalue("engine"))


def test_a_library_is_added_online_and_found(uow: Uow) -> None:
    with uow.write() as repos:
        library_id = repos.libraries.add(
            NewLibrary("Manga", LibraryType.MANGA, "a/b", False, "read-only")
        )

    info = LibraryInfo(
        library_id,
        "Manga",
        LibraryType.MANGA,
        "a/b",
        LibraryStatus.ONLINE,
        False,
        "read-only",
        0,
        0,
    )
    assert find(uow, library_id) == info
    with uow.read() as repos:
        assert repos.libraries.all() == [info]
        assert repos.libraries.location(library_id) == LibraryLocation("local", "a/b")


def test_libraries_are_listed_in_the_order_added(uow: Uow) -> None:
    ids = [add(uow, "b", "b"), add(uow, "a", "a")]

    with uow.read() as repos:
        assert [library.id for library in repos.libraries.all()] == ids
        assert repos.libraries.local() == [LocalLibrary("b", "b"), LocalLibrary("a", "a")]


def test_every_comic_but_a_missing_one_is_counted(uow: Uow, scanned: Scanned) -> None:
    library_id, other = add(uow), add(uow, "other", "other")
    scanned.comics(library_id, FileStatus.PRESENT, FileStatus.UNREADABLE, FileStatus.MISSING)
    found = find(uow, library_id)

    assert found is not None and found.comic_count == 2
    with uow.read() as repos:
        assert [library.comic_count for library in repos.libraries.all()] == [2, 0]
    assert find(uow, other) == replace(found, id=other, name="other", path="other", comic_count=0)


def test_a_change_keeps_what_it_does_not_give(uow: Uow) -> None:
    library_id = add(uow)
    with uow.write() as repos:
        assert repos.libraries.change(library_id, "Renamed", None)
        assert repos.libraries.change(library_id, None, LibraryType.MANGA)
        assert repos.libraries.change(library_id, None, None)

    info = find(uow, library_id)
    assert info is not None
    assert (info.name, info.type) == ("Renamed", LibraryType.MANGA)


def test_a_write_test_is_recorded_only_if_one_was_made(uow: Uow) -> None:
    library_id = add(uow)
    for access in (WriteAccess(False, "full"), None):
        with uow.write() as repos:
            assert repos.libraries.record_access(library_id, access)

    info = find(uow, library_id)
    assert info is not None
    assert (info.writable, info.writable_reason) == (False, "full")


def test_approving_covers_the_ids_that_were_waiting(uow: Uow, scanned: Scanned) -> None:
    library_id = add(uow)
    with uow.write() as repos:
        assert not repos.libraries.approve_waiting(library_id)
    scanned.waiting(library_id, [4, 7])
    with uow.write() as repos:
        assert repos.libraries.approve_waiting(library_id)
    scanned.waiting(library_id, [4, 8])

    assert scanned.approved(library_id) == [4, 7]


def test_a_removed_librarys_id_is_not_used_again(uow: Uow, scanned: Scanned) -> None:
    library_id = add(uow)
    scanned.comics(library_id, FileStatus.PRESENT)
    with uow.write() as repos:
        assert repos.libraries.remove(library_id)
        assert repos.libraries.find(library_id) is None

    assert find(uow, library_id) is None
    assert add(uow) > library_id


def test_an_unknown_library_is_neither_found_nor_changed(uow: Uow) -> None:
    with uow.write() as repos:
        assert repos.libraries.find(9) is None
        assert repos.libraries.location(9) is None
        assert not repos.libraries.change(9, "x", None)
        assert not repos.libraries.record_access(9, None)
        assert not repos.libraries.record_access(9, WriteAccess(True))
        assert not repos.libraries.approve_waiting(9)
        assert not repos.libraries.remove(9)
        assert repos.libraries.all() == []


def test_a_library_is_kept_only_if_its_transaction_is(uow: Uow) -> None:
    with pytest.raises(RuntimeError), uow.write() as repos:
        repos.libraries.add(NewLibrary("x", LibraryType.COMICS, "x", True, None))
        raise RuntimeError

    with uow.read() as repos:
        assert repos.libraries.all() == []


def test_a_library_that_has_gone_away_is_listed_as_offline(uow: Uow, scanned: Scanned) -> None:
    library_id = add(uow)

    scanned.gone_offline(library_id)

    found = find(uow, library_id)
    assert found is not None and found.status is LibraryStatus.OFFLINE
    with uow.read() as repos:
        assert [library.status for library in repos.libraries.all()] == [LibraryStatus.OFFLINE]
