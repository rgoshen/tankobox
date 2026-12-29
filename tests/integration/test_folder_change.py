"""What the check and the switch promise: a library's comics keep their records, progress
and history through a folder change, and nothing is written for a folder the library has
left.
"""

import contextlib
import errno
import shutil
from collections.abc import Iterator
from functools import partial
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine
from test_scanning import Env, book, info

from tankobox.application import folder_change
from tankobox.application.folder_change import CheckOutdated, FolderChange, NothingFound
from tankobox.application.jobs import JobStopped
from tankobox.application.libraries import (
    FolderRules,
    LibraryNotFound,
    OverlappingLibrary,
    UnusableFolder,
)
from tankobox.domain.comic import FileStatus, LibraryStatus, LibraryType
from tankobox.infrastructure import archives
from tankobox.infrastructure.db import upgrade
from tankobox.infrastructure.library_folders import LocalLibraryFolders
from tankobox.infrastructure.storage import storage_for
from tankobox.infrastructure.unit_of_work import SqliteUnitOfWork


@pytest.fixture
def env(engine: Engine, tmp_path: Path) -> Env:
    upgrade(engine)
    return Env(engine, tmp_path)


@pytest.fixture
def change(env: Env) -> FolderChange:
    return FolderChange(
        SqliteUnitOfWork(env.sessions),
        env.queue,
        LocalLibraryFolders(env.settings.libraries_dir),
        partial(storage_for, libraries_dir=env.settings.libraries_dir),
    )


def copy_to(env: Env, name: str, paths: list[str]) -> Path:
    """A new folder under the libraries folder, holding copies with new times."""
    target = env.settings.libraries_dir / name
    target.mkdir()
    for path in paths:
        shutil.copy(env.root / path, target / path)
    return target


def test_a_renamed_folder_keeps_everything(env: Env, change: FolderChange) -> None:
    for number in range(3):
        book(env.root / f"{number}.cbz", number, comicinfo=info(Title=f"Book {number}"))
    env.scan()
    env.read("1.cbz", 2)
    env.finished("0.cbz")
    before = env.state()
    history = env.history()

    env.root.rename(env.settings.libraries_dir / "renamed")

    check = change.check(env.library_id, "renamed")
    assert (check.total, check.found, check.missing, check.new_files) == (3, 3, 0, 0)
    assert check.usable is True

    change.use(env.library_id, check.id)
    env.scan()

    assert env.state() == before
    assert env.history() == history


def test_a_copy_with_new_times_keeps_everything(env: Env, change: FolderChange) -> None:
    for number in range(3):
        book(env.root / f"{number}.cbz", number)
    env.scan()
    env.read("2.cbz", 1)
    before = env.state()

    copy_to(env, "copy", ["0.cbz", "1.cbz", "2.cbz"])

    check = change.check(env.library_id, "copy")
    assert check.found == 3
    change.use(env.library_id, check.id)
    env.scan()

    assert env.state() == before


def test_a_half_copied_folder_marks_only_what_was_shown(env: Env, change: FolderChange) -> None:
    for number in range(3):
        book(env.root / f"{number}.cbz", number)
    env.scan()
    env.read("2.cbz", 2)

    copy_to(env, "copy", ["0.cbz", "1.cbz"])

    check = change.check(env.library_id, "copy")
    assert (check.total, check.found, check.missing, check.usable) == (3, 2, 1, True)

    change.use(env.library_id, check.id)
    env.scan()

    comics = env.comics()
    assert comics["2.cbz"].file_status is FileStatus.MISSING
    assert comics["0.cbz"].file_status is FileStatus.PRESENT
    assert comics["1.cbz"].file_status is FileStatus.PRESENT
    assert env.progress() == {comics["2.cbz"].id: 2}
    assert env.library().pending_missing == 0


def test_one_more_that_goes_after_the_check_is_asked_about(env: Env, change: FolderChange) -> None:
    for number in range(3):
        book(env.root / f"{number}.cbz", number)
    env.scan()

    copy_to(env, "copy", ["0.cbz", "1.cbz", "2.cbz"])
    check = change.check(env.library_id, "copy")
    change.use(env.library_id, check.id)
    (env.settings.libraries_dir / "copy" / "1.cbz").unlink()
    env.scan()

    assert env.library().pending_missing == 1
    assert env.comics()["1.cbz"].file_status is FileStatus.PRESENT


def test_a_folder_with_none_of_the_comics_is_refused(env: Env, change: FolderChange) -> None:
    for number in range(3):
        book(env.root / f"{number}.cbz", number)
    env.scan()
    library = env.library()
    row = (
        library.root_path,
        library.status,
        library.just_moved,
        library.pending_missing,
        list(library.waiting_ids),
        list(library.approved_ids),
        dict(library.unread_files),
    )

    book(env.settings.libraries_dir / "wrong" / "other.cbz", 99)

    check = change.check(env.library_id, "wrong")
    assert (check.total, check.found, check.missing, check.new_files) == (3, 0, 3, 1)
    assert check.usable is False

    with pytest.raises(NothingFound):
        change.use(env.library_id, check.id)

    after = env.library()
    assert (
        after.root_path,
        after.status,
        after.just_moved,
        after.pending_missing,
        list(after.waiting_ids),
        list(after.approved_ids),
        dict(after.unread_files),
    ) == row


def test_an_offline_library_can_be_moved(env: Env, change: FolderChange) -> None:
    for number in range(3):
        book(env.root / f"{number}.cbz", number)
    env.scan()
    env.read("0.cbz", 1)
    env.root.rename(env.root.with_name("dropped"))
    env.scan()
    assert env.library().status is LibraryStatus.OFFLINE

    check = change.check(env.library_id, "dropped")
    assert check.found == 3
    change.use(env.library_id, check.id)
    env.scan()

    assert env.library().status is LibraryStatus.ONLINE
    assert env.comics()["0.cbz"].file_status is FileStatus.PRESENT
    assert env.progress() == {env.comics()["0.cbz"].id: 1}


def test_a_library_with_no_comics_can_be_moved(env: Env, change: FolderChange) -> None:
    (env.settings.libraries_dir / "elsewhere").mkdir()

    check = change.check(env.library_id, "elsewhere")
    assert (check.total, check.found, check.usable) == (0, 0, True)

    change.use(env.library_id, check.id)
    env.scan()

    assert env.library().root_path == "elsewhere"
    assert env.library().status is LibraryStatus.ONLINE


def test_a_scan_of_the_old_folder_writes_nothing_after_the_switch(
    env: Env, change: FolderChange, monkeypatch: pytest.MonkeyPatch
) -> None:
    for number in range(3):
        book(env.root / f"{number}.cbz", number)
    env.scan()
    book(env.root / "new.cbz", 9)
    target = env.settings.libraries_dir / "renamed"
    target.mkdir()
    for number in range(3):
        shutil.copy(env.root / f"{number}.cbz", target / f"{number}.cbz")
    check = change.check(env.library_id, "renamed")
    assert check.found == 3

    switched = False
    real_open = archives.open_comic

    def spy(source: Any, limits: Any = None) -> Any:
        nonlocal switched
        if not switched:
            switched = True
            change.use(env.library_id, check.id)
        return real_open(source, limits)

    monkeypatch.setattr(archives, "open_comic", spy)

    with pytest.raises(JobStopped):
        env.scan()

    assert "new.cbz" not in env.comics()
    assert env.library().root_path == "renamed"


def test_a_confirmation_is_not_asked_about_again_when_a_scan_puts_it_off(
    env: Env, change: FolderChange, monkeypatch: pytest.MonkeyPatch
) -> None:
    book(env.root / "a.cbz", 1)
    book(env.root / "b.cbz", 2)
    env.scan()
    env.read("a.cbz", 2)
    comic_a = env.comics()["a.cbz"].id

    # The new folder is half copied: a.cbz is not there, so the check shows it as
    # not found and the switch records the confirmation.
    target = env.settings.libraries_dir / "moved"
    target.mkdir()
    shutil.copy(env.root / "b.cbz", target / "b.cbz")
    check = change.check(env.library_id, "moved")
    assert (check.found, check.missing) == (1, 1)
    change.use(env.library_id, check.id)

    # The rest of the copy arrives, but a.cbz comes wrong — a different comic
    # where the old one was — and a new file the first scan cannot read.
    book(target / "a.cbz", 9)
    book(target / "new.cbz", 8)
    real_open = archives.open_comic

    def fail_new(source: Any, limits: Any = None) -> Any:
        if source.name.endswith("new.cbz"):
            raise PermissionError(errno.EACCES, "Permission denied")
        return real_open(source, limits)

    monkeypatch.setattr(archives, "open_comic", fail_new)
    env.scan()
    monkeypatch.undo()

    # The second scan decides the wrong copy is a comic of its own. The
    # confirmation must still mark the old comic, not ask about it again.
    env.scan()

    comics = env.comics()
    assert comics["a.cbz"].id != comic_a
    assert comics[f"/{comic_a}/a.cbz"].file_status is FileStatus.MISSING
    assert env.progress() == {comic_a: 2}
    assert env.library().pending_missing == 0


class Locked(SqliteUnitOfWork):
    """A unit of work that says whether a write is open."""

    writing = False

    @contextlib.contextmanager
    def write(self) -> Iterator[Any]:
        self.writing = True
        try:
            with super().write() as repos:
                yield repos
        finally:
            self.writing = False


def test_no_file_system_call_while_the_database_is_locked(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    book(env.root / "a.cbz", 1)
    env.scan()
    target = env.settings.libraries_dir / "moved"
    target.mkdir()
    shutil.copy(env.root / "a.cbz", target / "a.cbz")

    uow = Locked(env.sessions)
    change = FolderChange(
        uow,
        env.queue,
        LocalLibraryFolders(env.settings.libraries_dir),
        partial(storage_for, libraries_dir=env.settings.libraries_dir),
    )
    calls: list[tuple[str, bool]] = []
    real_refuse = FolderRules.refuse_overlap
    real_probe = LocalLibraryFolders.probe_write

    def refuse(self: FolderRules, libraries: Any, path: str) -> None:
        calls.append(("overlap", uow.writing))
        return real_refuse(self, libraries, path)

    def probe(self: LocalLibraryFolders, path: str) -> Any:
        calls.append(("probe", uow.writing))
        return real_probe(self, path)

    monkeypatch.setattr(FolderRules, "refuse_overlap", refuse)
    monkeypatch.setattr(LocalLibraryFolders, "probe_write", probe)

    check = change.check(env.library_id, "moved")
    change.use(env.library_id, check.id)

    # A share that stopped answering would hang the write lock, and with it every
    # other write, so the file system is asked only outside the lock.
    assert calls
    assert all(writing is False for _, writing in calls)


def test_an_older_check_is_outdated_before_the_folder_is_probed(
    env: Env, change: FolderChange
) -> None:
    book(env.root / "a.cbz", 1)
    env.scan()
    make = env.settings.libraries_dir
    (make / "moved").mkdir()
    shutil.copy(env.root / "a.cbz", make / "moved" / "a.cbz")
    older = change.check(env.library_id, "moved")
    (make / "temp").mkdir()
    shutil.copy(env.root / "a.cbz", make / "temp" / "a.cbz")
    change.check(env.library_id, "temp")
    shutil.rmtree(make / "temp")

    # The newer check's folder has gone: the answer is the older check being
    # outdated, not a refusal about that folder.
    with pytest.raises(CheckOutdated):
        change.use(env.library_id, older.id)


def test_an_overlap_is_refused_before_the_folder_is_probed(
    env: Env, change: FolderChange, monkeypatch: pytest.MonkeyPatch
) -> None:
    book(env.root / "a.cbz", 1)
    env.scan()
    target = env.settings.libraries_dir / "free"
    target.mkdir()
    check = change.check(env.library_id, "free")
    # The folder is taken by another library after the check was made.
    env.service.add("Later", LibraryType.COMICS, "free")

    probed: list[str] = []
    real_probe = LocalLibraryFolders.probe_write

    def probe(self: LocalLibraryFolders, path: str) -> Any:
        probed.append(path)
        return real_probe(self, path)

    monkeypatch.setattr(LocalLibraryFolders, "probe_write", probe)

    with pytest.raises(OverlappingLibrary):
        change.use(env.library_id, check.id)

    # A probe is never run in another library's folder.
    assert probed == []


def test_a_confirmation_survives_a_file_it_could_not_read(
    env: Env, change: FolderChange, monkeypatch: pytest.MonkeyPatch
) -> None:
    book(env.root / "a.cbz", 1)
    book(env.root / "b.cbz", 2)
    env.scan()
    env.read("a.cbz", 2)
    comic_a = env.comics()["a.cbz"].id

    # The new folder is half copied: a.cbz is not there, so the check shows it as
    # not found and the switch records the confirmation.
    target = env.settings.libraries_dir / "moved"
    target.mkdir()
    shutil.copy(env.root / "b.cbz", target / "b.cbz")
    check = change.check(env.library_id, "moved")
    assert (check.found, check.missing) == (1, 1)
    change.use(env.library_id, check.id)

    # The copy of a.cbz arrives, but the first scan cannot read it.
    (target / "a.cbz").write_bytes(b"not a comic")
    real_open = archives.open_comic

    def fail_a(source: Any, limits: Any = None) -> Any:
        if source.name.endswith("a.cbz"):
            raise PermissionError(errno.EACCES, "Permission denied")
        return real_open(source, limits)

    monkeypatch.setattr(archives, "open_comic", fail_a)
    env.scan()
    monkeypatch.undo()

    # A comic the scan could not read is not resolved, so the confirmation
    # stays for the next scan.
    assert env.library().approved_ids == [comic_a]

    # The second scan can read it, with pages of its own.
    book(target / "a.cbz", 9)
    env.scan()

    comics = env.comics()
    assert comics["a.cbz"].id != comic_a
    assert comics[f"/{comic_a}/a.cbz"].file_status is FileStatus.MISSING
    assert env.progress() == {comic_a: 2}
    assert env.library().pending_missing == 0


def test_a_confirmation_survives_a_damaged_file(env: Env, change: FolderChange) -> None:
    book(env.root / "a.cbz", 1)
    book(env.root / "b.cbz", 2)
    env.scan()
    comic_a = env.comics()["a.cbz"].id

    target = env.settings.libraries_dir / "moved"
    target.mkdir()
    shutil.copy(env.root / "b.cbz", target / "b.cbz")
    check = change.check(env.library_id, "moved")
    change.use(env.library_id, check.id)

    # The copy of a.cbz arrives cut short: the first scan cannot read it through.
    (target / "a.cbz").write_bytes((env.root / "a.cbz").read_bytes()[:24])
    env.scan()
    assert env.library().approved_ids == [comic_a]

    book(target / "a.cbz", 9)
    env.scan()
    assert env.library().pending_missing == 0


def test_a_folder_holding_comics_already_marked_missing_is_usable(
    env: Env, change: FolderChange
) -> None:
    for number in range(10):
        book(env.root / f"{number}.cbz", number)
    env.scan()

    # Nine of the ten move on to the new folder: fewer than ten go at once, so
    # the scan marks them missing without asking.
    target = env.settings.libraries_dir / "new"
    target.mkdir()
    for number in range(9):
        shutil.move(env.root / f"{number}.cbz", target / f"{number}.cbz")
    env.scan()
    assert env.library().pending_missing == 0

    check = change.check(env.library_id, "new")
    # The folder holds nine of the library's comics, marked missing or not.
    assert (check.total, check.found, check.missing, check.new_files) == (10, 9, 1, 0)
    assert check.usable


def test_going_back_finds_a_displaced_comic_by_its_own_path(env: Env, change: FolderChange) -> None:
    for name in ("a", "b", "c"):
        book(env.root / f"{name}.cbz", len(name))
    env.scan()

    target = env.settings.libraries_dir / "moved"
    target.mkdir()
    for name in ("a", "b", "c"):
        shutil.copy(env.root / f"{name}.cbz", target / f"{name}.cbz")
    check = change.check(env.library_id, "moved")
    change.use(env.library_id, check.id)

    # One file in the copy gets other pages: the scan displaces the old comic
    # under a path no file can have, and gives the file a record of its own.
    book(target / "a.cbz", 9)
    env.scan()

    check = change.check(env.library_id, "comics")
    # The old folder holds the displaced comic's own file at its own size.
    assert (check.total, check.found, check.missing, check.new_files) == (4, 3, 1, 0)


def test_a_changed_library_makes_the_check_outdated(env: Env, change: FolderChange) -> None:
    for number in range(3):
        book(env.root / f"{number}.cbz", number)
    env.scan()
    copy_to(env, "copy", ["0.cbz", "1.cbz", "2.cbz"])
    check = change.check(env.library_id, "copy")

    book(env.root / "3.cbz", 3)
    env.scan()

    with pytest.raises(CheckOutdated):
        change.use(env.library_id, check.id)


def test_an_older_check_is_outdated(env: Env, change: FolderChange) -> None:
    book(env.root / "0.cbz", 0)
    env.scan()
    copy_to(env, "copy", ["0.cbz"])
    old = change.check(env.library_id, "copy")
    newer = change.check(env.library_id, "copy")
    assert newer.id > old.id

    with pytest.raises(CheckOutdated):
        change.use(env.library_id, old.id)

    assert change.current(env.library_id) == newer


def test_the_present_folder_is_refused(env: Env, change: FolderChange) -> None:
    book(env.root / "0.cbz", 0)
    env.scan()

    with pytest.raises(UnusableFolder, match="already"):
        change.check(env.library_id, "comics")


def test_a_check_made_after_the_library_is_gone_says_so(
    env: Env, change: FolderChange, monkeypatch: pytest.MonkeyPatch
) -> None:
    book(env.root / "0.cbz", 0)
    env.scan()
    copy_to(env, "moved", ["0.cbz"])
    listing = folder_change.find_comics

    def gone(storage: Any, skipped: Any = None) -> Any:
        # The library is removed while the folder is being listed.
        env.service.delete(env.library_id)
        return listing(storage, skipped)

    monkeypatch.setattr(folder_change, "find_comics", gone)

    with pytest.raises(LibraryNotFound):
        change.check(env.library_id, "moved")


def test_the_new_folder_may_be_inside_the_old_one(env: Env, change: FolderChange) -> None:
    for number in range(3):
        book(env.root / f"{number}.cbz", number)
    env.scan()
    before = env.state()
    inner = env.root / "inner"
    inner.mkdir()
    for number in range(3):
        shutil.copy(env.root / f"{number}.cbz", inner / f"{number}.cbz")

    check = change.check(env.library_id, "comics/inner")
    assert check.found == 3

    change.use(env.library_id, check.id)
    env.scan()

    assert env.library().root_path == "comics/inner"
    assert env.state() == before


def test_another_librarys_folder_is_refused(env: Env, change: FolderChange) -> None:
    book(env.root / "0.cbz", 0)
    env.scan()
    (env.settings.libraries_dir / "other").mkdir()
    env.service.add("B", LibraryType.COMICS, "other")

    with pytest.raises(OverlappingLibrary):
        change.check(env.library_id, "other")

    free = env.settings.libraries_dir / "free"
    free.mkdir()
    shutil.copy(env.root / "0.cbz", free / "0.cbz")
    check = change.check(env.library_id, "free")

    # The folder is taken by another library after the check was made.
    env.service.add("C", LibraryType.COMICS, "free")

    with pytest.raises(OverlappingLibrary):
        change.use(env.library_id, check.id)


def test_going_back_restores_everything(env: Env, change: FolderChange) -> None:
    for number in range(3):
        book(env.root / f"{number}.cbz", number, comicinfo=info(Title=f"Book {number}"))
    env.scan()
    env.read("1.cbz", 2)
    env.finished("0.cbz")
    before = env.state()
    history = env.history()

    copy_to(env, "copy", ["0.cbz", "1.cbz", "2.cbz"])
    check = change.check(env.library_id, "copy")
    change.use(env.library_id, check.id)
    env.scan()
    assert env.state() == before

    back = change.check(env.library_id, "comics")
    assert back.found == 3
    change.use(env.library_id, back.id)
    env.scan()

    assert env.state() == before
    assert env.history() == history
    assert env.library().root_path == "comics"
