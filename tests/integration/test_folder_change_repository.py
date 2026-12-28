"""What a folder change keeps: the newest check of each library's new folder, and the switch."""

import pytest
from sqlalchemy import Engine, select

from tankobox.application.ports.folder_change import NewCheck
from tankobox.application.ports.folders import WriteAccess
from tankobox.domain.comic import LibraryStatus, LibraryType
from tankobox.infrastructure.db import session_factory, upgrade, write_transaction
from tankobox.infrastructure.tables import Library, LibraryCheck
from tankobox.infrastructure.unit_of_work import SqliteUnitOfWork

CHECK = NewCheck(
    library_id=1, root_path="new", total=3, missing_ids=[2, 1], new_files=4, digest="d"
)


@pytest.fixture
def uow(engine: Engine) -> SqliteUnitOfWork:
    """One library, with what a scan left of it, and no check."""
    upgrade(engine)
    with write_transaction(session_factory(engine)) as session:
        session.add(
            Library(
                id=1,
                name="L",
                type=LibraryType.COMICS,
                root_path="old",
                pending_missing=5,
                waiting_ids=[9],
                unread_files={"x.cbz": [1, 2]},
            )
        )
    return SqliteUnitOfWork(session_factory(engine))


def kept(uow: SqliteUnitOfWork, engine: Engine) -> list[LibraryCheck]:
    with session_factory(engine)() as session:
        return list(session.scalars(select(LibraryCheck)))


def test_a_library_has_no_check_until_one_is_kept(uow: SqliteUnitOfWork) -> None:
    with uow.read() as repos:
        assert repos.folder_changes.find(1) is None


def test_replacing_keeps_one_check_with_an_id_no_check_has_had(
    uow: SqliteUnitOfWork, engine: Engine
) -> None:
    with uow.write() as repos:
        first = repos.folder_changes.replace(CHECK)
        second = repos.folder_changes.replace(CHECK)
    assert second.id > first.id
    assert [row.id for row in kept(uow, engine)] == [second.id]
    with uow.read() as repos:
        found = repos.folder_changes.find(1)
    assert found == second
    assert found.looked is False
    assert found.job_id is None
    assert found.missing_ids == [2, 1]
    assert found.root_path == "new"
    assert found.total == 3
    assert found.new_files == 4
    assert found.digest == "d"


def test_removing_the_library_removes_its_check(uow: SqliteUnitOfWork, engine: Engine) -> None:
    with uow.write() as repos:
        repos.folder_changes.replace(CHECK)
        repos.libraries.remove(1)
    assert kept(uow, engine) == []


def test_move_switches_the_library_and_spends_its_check(
    uow: SqliteUnitOfWork, engine: Engine
) -> None:
    with uow.write() as repos:
        repos.folder_changes.replace(CHECK)
        repos.scans.set_status(1, LibraryStatus.OFFLINE)
        repos.folder_changes.move(1, "new", WriteAccess(False, "read-only"), [7, 8])
    with session_factory(engine)() as session:
        library = session.get(Library, 1)
        assert library is not None
        assert library.root_path == "new"
        assert library.writable is False
        assert library.writable_reason == "read-only"
        assert library.status is LibraryStatus.ONLINE
        assert library.just_moved is True
        assert library.waiting_ids == [7, 8]
        assert library.approved_ids == [7, 8]
        assert library.pending_missing == 0
        assert library.unread_files == {}
    with uow.read() as repos:
        assert repos.folder_changes.find(1) is None


def test_move_works_when_there_is_no_check(uow: SqliteUnitOfWork) -> None:
    with uow.write() as repos:
        repos.folder_changes.move(1, "new", WriteAccess(True, None), [])
    with uow.read() as repos:
        assert repos.folder_changes.find(1) is None
