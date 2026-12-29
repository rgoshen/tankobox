"""What the check and the switch promise: a library's comics keep their records, progress
and history through a folder change, and nothing is written for a folder the library has
left.
"""

import contextlib
import errno
import shutil
import threading
from collections.abc import Iterator
from functools import partial
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, select
from test_scanning import Env, book, info, tree

from tankobox.application import folder_change
from tankobox.application.folder_change import CheckOutdated, FolderChange, NothingFound
from tankobox.application.jobs import Job, JobContext, JobState, JobStopped, Lane
from tankobox.application.libraries import (
    FolderRules,
    LibraryNotFound,
    OverlappingLibrary,
    UnusableFolder,
)
from tankobox.application.ports.comics import MissingToolError, OpenComic, UnreadableComic
from tankobox.application.ports.storage import StorageUnavailable
from tankobox.domain.comic import FileStatus, LibraryStatus, LibraryType
from tankobox.infrastructure import archives
from tankobox.infrastructure.db import upgrade
from tankobox.infrastructure.library_folders import LocalLibraryFolders
from tankobox.infrastructure.storage import storage_for
from tankobox.infrastructure.tables import Job as JobRow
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


# Looking inside the files: the deeper check that matches by pages what the quick
# check could not. Task 7 of the plan of 2026-12-27.


def copy_renamed(env: Env, name: str, pairs: list[tuple[str, str]]) -> Path:
    """A new folder under the libraries folder, holding copies of the library's
    files under other names, so the quick check finds none of them."""
    target = env.settings.libraries_dir / name
    target.mkdir()
    for old, new in pairs:
        destination = target / new
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(env.root / old, destination)
    return target


def start_look(env: Env, change: FolderChange, library_id: int, check_id: int) -> Job:
    """Asks for the deeper check, as the route does, and claims its job as the worker would."""
    assert change.look(library_id, check_id).looking == "running"
    job = env.queue.claim(Lane.LONG, "test")
    assert job is not None
    assert job.kind == "look_inside"
    return job


def run_look(env: Env, job: Job, *, open_comic: OpenComic | None = None) -> Job:
    """Runs a claimed job the way the worker does, and returns it as it ended.

    A stopped job is queued again, and a failing one is failed, as ``Worker._handle`` does.
    """
    context = JobContext(env.queue, job, threading.Event(), progress_interval=0)
    try:
        folder_change.look_inside(
            context,
            job.payload,
            uow=SqliteUnitOfWork(env.sessions),
            open_comic=open_comic if open_comic is not None else archives.open_comic,
            storages=partial(storage_for, libraries_dir=env.settings.libraries_dir),
        )
    except JobStopped:
        env.queue.release(job)
    except BaseException:
        env.queue.fail(job, "Something went wrong. The log has the details.")
        raise
    env.queue.finish(job)
    finished = env.queue.get(job.id)
    assert finished is not None
    return finished


def kept(env: Env) -> object:
    """Every comic's identity and what the user has of it, whatever its path is now."""
    comics = {
        comic.id: (comic.fingerprint, comic.file_status, comic.size)
        for comic in env.comics().values()
    }
    return comics, env.progress(), env.library().status


def cover_files(env: Env) -> list[str]:
    root = env.settings.config_dir / "thumbnails"
    if not root.exists():
        return []
    return sorted(str(path.relative_to(root)) for path in root.rglob("*"))


def test_looking_inside_finds_renamed_and_rearranged_files(env: Env, change: FolderChange) -> None:
    for number in range(3):
        book(env.root / f"{number}.cbz", number, comicinfo=info(Title=f"Book {number}"))
    env.scan()
    env.read("1.cbz", 2)
    env.finished("0.cbz")
    before = kept(env)
    history = env.history()

    copy_renamed(
        env,
        "moved",
        [("0.cbz", "renamed-z.cbz"), ("1.cbz", "inner/renamed-a.cbz"), ("2.cbz", "renamed-m.cbz")],
    )
    check = change.check(env.library_id, "moved")
    assert (check.total, check.found, check.missing, check.usable) == (3, 0, 3, False)

    job = start_look(env, change, env.library_id, check.id)
    assert run_look(env, job).state is JobState.DONE

    looked = change.current(env.library_id)
    assert looked is not None
    assert (
        looked.looking,
        looked.found,
        looked.missing,
        looked.new_files,
        looked.usable,
    ) == ("done", 3, 0, 0, True)
    assert (looked.looked_at, looked.to_look_at) == (3, 3)

    change.use(env.library_id, looked.id)
    env.scan()

    assert kept(env) == before
    assert env.history() == history


def test_two_copies_of_one_comic_are_not_matched(env: Env, change: FolderChange) -> None:
    book(env.root / "a.cbz", 1)
    book(env.root / "b.cbz", 2)
    env.scan()
    comic_a = env.comics()["a.cbz"].id
    comic_b = env.comics()["b.cbz"].id

    copy_renamed(env, "moved", [("a.cbz", "one.cbz"), ("a.cbz", "two.cbz"), ("b.cbz", "three.cbz")])
    check = change.check(env.library_id, "moved")
    assert (check.total, check.found, check.missing, check.new_files) == (2, 0, 2, 3)

    job = start_look(env, change, env.library_id, check.id)
    assert run_look(env, job).state is JobState.DONE

    looked = change.current(env.library_id)
    assert looked is not None
    # Two files hold one comic's pages: no guess is made between them. The other
    # comic's one file is its own.
    assert (looked.found, looked.missing, looked.new_files) == (1, 1, 2)
    assert looked.usable is True

    # The one comic is found by its pages and keeps its record through the switch;
    # the other, confirmed as not found, is marked missing, and the two copies
    # become comics of their own.
    change.use(env.library_id, looked.id)
    env.scan()
    comics = env.comics()
    assert comics["three.cbz"].id == comic_b
    assert comics["a.cbz"].id == comic_a
    assert comics["a.cbz"].file_status is FileStatus.MISSING
    assert comics["one.cbz"].id != comic_a
    assert comics["two.cbz"].id != comic_a
    assert env.library().pending_missing == 0


def test_a_comic_never_read_is_not_found(env: Env, change: FolderChange) -> None:
    (env.root / "a.cbz").write_bytes(b"not a comic")
    book(env.root / "b.cbz", 2)
    env.scan()
    never = env.comics()["a.cbz"]
    assert never.file_status is FileStatus.UNREADABLE
    assert never.fingerprint is None

    # In the new folder the file arrives whole, under its own name, but the comic
    # has no fingerprint to match it by, so only the quick check could have found
    # it — and its size changed, so it could not.
    target = env.settings.libraries_dir / "moved"
    target.mkdir()
    shutil.copy(env.root / "b.cbz", target / "b.cbz")
    book(target / "a.cbz", 7)
    check = change.check(env.library_id, "moved")
    assert (check.found, check.missing, check.new_files) == (1, 1, 1)

    job = start_look(env, change, env.library_id, check.id)
    assert run_look(env, job).state is JobState.DONE

    looked = change.current(env.library_id)
    assert looked is not None
    assert (looked.looking, looked.found, looked.missing, looked.new_files) == ("done", 1, 1, 1)
    assert looked.usable is True


def test_a_wrong_folder_stays_unusable_after_looking_inside(env: Env, change: FolderChange) -> None:
    for number in range(3):
        book(env.root / f"{number}.cbz", number)
    env.scan()
    book(env.settings.libraries_dir / "wrong" / "other.cbz", 99)

    check = change.check(env.library_id, "wrong")
    assert check.usable is False

    job = start_look(env, change, env.library_id, check.id)
    assert run_look(env, job).state is JobState.DONE

    looked = change.current(env.library_id)
    assert looked is not None
    assert (
        looked.looking,
        looked.usable,
        looked.found,
        looked.missing,
        looked.new_files,
    ) == ("done", False, 0, 3, 1)
    with pytest.raises(NothingFound):
        change.use(env.library_id, looked.id)


def test_looking_inside_writes_no_cover_and_changes_no_file(env: Env, change: FolderChange) -> None:
    book(env.root / "a.cbz", 1)
    book(env.root / "b.cbz", 2)
    env.scan()
    copy_renamed(env, "moved", [("a.cbz", "renamed.cbz"), ("b.cbz", "other.cbz")])
    check = change.check(env.library_id, "moved")

    moved = env.settings.libraries_dir / "moved"
    files_before = tree(moved)
    covers_before = cover_files(env)
    comics_before = {comic.id: comic.fingerprint for comic in env.comics().values()}

    job = start_look(env, change, env.library_id, check.id)
    run_look(env, job)

    assert tree(moved) == files_before
    assert cover_files(env) == covers_before
    assert {comic.id: comic.fingerprint for comic in env.comics().values()} == comics_before


def test_a_damaged_file_does_not_stop_looking_inside(env: Env, change: FolderChange) -> None:
    book(env.root / "a.cbz", 1)
    book(env.root / "b.cbz", 2)
    env.scan()
    target = env.settings.libraries_dir / "moved"
    target.mkdir()
    shutil.copy(env.root / "a.cbz", target / "renamed.cbz")
    shutil.copy(env.root / "b.cbz", target / "b.cbz")
    (target / "junk.cbz").write_bytes(b"not a comic")

    check = change.check(env.library_id, "moved")
    assert (check.found, check.missing, check.new_files) == (1, 1, 2)

    job = start_look(env, change, env.library_id, check.id)
    assert run_look(env, job).state is JobState.DONE

    looked = change.current(env.library_id)
    assert looked is not None
    # The junk is passed over and stays a new file; the renamed comic is found.
    assert (looked.looking, looked.found, looked.missing, looked.new_files) == ("done", 2, 0, 1)


def test_a_file_needing_a_missing_tool_is_passed_over(env: Env, change: FolderChange) -> None:
    book(env.root / "a.cbz", 1)
    book(env.root / "b.cbz", 2)
    env.scan()
    copy_renamed(env, "moved", [("a.cbz", "renamed.cbz"), ("b.cbz", "other.cbz")])
    check = change.check(env.library_id, "moved")

    def no_tool(source: Any, limits: Any = None) -> Any:
        if source.name.endswith("other.cbz"):
            raise MissingToolError()
        return archives.open_comic(source, limits)

    job = start_look(env, change, env.library_id, check.id)
    assert run_look(env, job, open_comic=no_tool).state is JobState.DONE

    looked = change.current(env.library_id)
    assert looked is not None
    # The file needing the missing tool is passed over, as a scan's own reading
    # passes it over per file, and stays a new file; the other is found by its
    # pages, and the job goes on to record.
    assert (looked.looking, looked.found, looked.missing, looked.new_files) == (
        "done",
        1,
        1,
        1,
    )


def test_a_file_that_cannot_be_read_is_passed_over_while_the_storage_is_there(
    env: Env, change: FolderChange
) -> None:
    for seed, name in enumerate(("a", "b", "c"), start=1):
        book(env.root / f"{name}.cbz", seed)
    env.scan()
    copy_renamed(
        env,
        "moved",
        [("a.cbz", "renamed.cbz"), ("b.cbz", "other.cbz"), ("c.cbz", "third.cbz")],
    )
    check = change.check(env.library_id, "moved")

    def unreadable(source: Any, limits: Any = None) -> Any:
        if source.name == "renamed.cbz":
            raise PermissionError(errno.EACCES, "Permission denied")
        if source.name == "other.cbz":
            raise MemoryError()
        return archives.open_comic(source, limits)

    job = start_look(env, change, env.library_id, check.id)
    assert run_look(env, job, open_comic=unreadable).state is JobState.DONE

    looked = change.current(env.library_id)
    assert looked is not None
    # The two files are passed over and stay new; the third is found by its
    # pages, and the job goes on to record.
    assert (looked.looking, looked.found, looked.missing, looked.new_files) == ("done", 1, 2, 2)


def test_a_share_that_drops_while_a_file_is_read_is_seen(env: Env, change: FolderChange) -> None:
    book(env.root / "a.cbz", 1)
    env.scan()
    copy_renamed(env, "moved", [("a.cbz", "renamed.cbz")])
    check = change.check(env.library_id, "moved")

    def dropped(source: Any, limits: Any = None) -> Any:
        # The share goes away mid-read, and the good file looks cut off.
        (env.settings.libraries_dir / "moved" / "renamed.cbz").unlink()
        raise UnreadableComic("It looks cut off.")

    job = start_look(env, change, env.library_id, check.id)
    with pytest.raises(OSError):
        run_look(env, job, open_comic=dropped)

    assert env.queue.get(job.id).state is JobState.FAILED
    looked = change.current(env.library_id)
    assert looked is not None
    # Nothing is recorded: the error of the storage is seen, not passed over.
    assert (looked.looking, looked.found, looked.missing) == ("failed", 0, 1)


def test_every_file_advances_the_progress_and_the_job_keeps_its_word(
    env: Env, change: FolderChange
) -> None:
    book(env.root / "a.cbz", 1)
    env.scan()
    target = env.settings.libraries_dir / "moved"
    target.mkdir()
    shutil.copy(env.root / "a.cbz", target / "renamed.cbz")
    (target / "junk.cbz").write_bytes(b"not a comic")
    check = change.check(env.library_id, "moved")

    job = start_look(env, change, env.library_id, check.id)
    finished = run_look(env, job)

    assert finished.message == "Looking inside the files"
    looked = change.current(env.library_id)
    assert looked is not None
    # The damaged file is passed over, and still counts as looked at.
    assert (looked.looked_at, looked.to_look_at) == (2, 2)


def test_a_look_after_the_library_changed_records_a_digest_it_can_be_used_with(
    env: Env, change: FolderChange
) -> None:
    for seed, name in enumerate(("a", "b"), start=1):
        book(env.root / f"{name}.cbz", seed)
    env.scan()
    copy_renamed(env, "moved", [("a.cbz", "renamed-a.cbz"), ("b.cbz", "renamed-b.cbz")])
    check = change.check(env.library_id, "moved")

    # A scan adds a comic after the check was made.
    book(env.root / "c.cbz", 3)
    env.scan()

    job = start_look(env, change, env.library_id, check.id)
    assert run_look(env, job).state is JobState.DONE

    looked = change.current(env.library_id)
    assert looked is not None
    assert (looked.total, looked.found, looked.missing) == (3, 2, 1)
    # The switch can be made with these numbers, though the library has changed
    # since the check: the digest is of the comics the numbers were worked out from.
    change.use(env.library_id, looked.id)
    env.scan()

    comics = env.comics()
    assert comics["renamed-a.cbz"].file_status is FileStatus.PRESENT
    assert comics["c.cbz"].file_status is FileStatus.MISSING


def test_a_looked_check_gets_a_new_id_so_an_older_window_is_refused(
    env: Env, change: FolderChange
) -> None:
    book(env.root / "a.cbz", 1)
    env.scan()
    env.read("a.cbz", 2)
    copy_renamed(env, "moved", [("a.cbz", "renamed.cbz")])
    check = change.check(env.library_id, "moved")

    job = start_look(env, change, env.library_id, check.id)
    assert run_look(env, job).state is JobState.DONE

    looked = change.current(env.library_id)
    assert looked is not None
    # The deeper check's numbers are a check of their own: a window still
    # showing the quick numbers is refused, and shows the new ones instead.
    assert looked.id != check.id
    with pytest.raises(CheckOutdated):
        change.use(env.library_id, check.id)

    change.use(env.library_id, looked.id)
    env.scan()

    assert env.progress() == {env.comics()["renamed.cbz"].id: 2}


def _finish_look(env: Env, job: Job) -> None:
    """Claims and runs a queued job, as the worker would."""
    claimed = env.queue.claim(Lane.LONG, "test")
    assert claimed is not None and claimed.id == job.id
    context = JobContext(env.queue, claimed, threading.Event(), progress_interval=0)
    folder_change.look_inside(
        context,
        claimed.payload,
        uow=SqliteUnitOfWork(env.sessions),
        open_comic=archives.open_comic,
        storages=partial(storage_for, libraries_dir=env.settings.libraries_dir),
    )
    env.queue.finish(claimed)


def test_a_look_whose_job_ends_before_the_answer_is_answered_as_done(
    env: Env, change: FolderChange, monkeypatch: pytest.MonkeyPatch
) -> None:
    book(env.root / "a.cbz", 1)
    env.scan()
    copy_renamed(env, "moved", [("a.cbz", "renamed.cbz")])
    check = change.check(env.library_id, "moved")

    real_get = env.queue.get
    ran = False

    def get(job_id: int) -> Job | None:
        nonlocal ran
        job = real_get(job_id)
        if job is not None and job.state is JobState.QUEUED and not ran:
            # The worker claims and finishes the job before the answer is read.
            ran = True
            _finish_look(env, job)
            job = real_get(job_id)
        return job

    monkeypatch.setattr(env.queue, "get", get)
    started = change.look(env.library_id, check.id)

    # The look worked, and the answer knows it.
    assert started.looking == "done"


def test_a_current_answer_does_not_call_a_finished_look_failed(
    env: Env, change: FolderChange, monkeypatch: pytest.MonkeyPatch
) -> None:
    book(env.root / "a.cbz", 1)
    env.scan()
    copy_renamed(env, "moved", [("a.cbz", "renamed.cbz")])
    check = change.check(env.library_id, "moved")
    change.look(env.library_id, check.id)

    real_get = env.queue.get
    ran = False

    def get(job_id: int) -> Job | None:
        nonlocal ran
        job = real_get(job_id)
        if job is not None and job.state is JobState.QUEUED and not ran:
            ran = True
            _finish_look(env, job)
            job = real_get(job_id)
        return job

    monkeypatch.setattr(env.queue, "get", get)
    asked = change.current(env.library_id)

    assert asked is not None and asked.looking == "done"


def test_a_look_that_is_done_is_answered_as_it_is(env: Env, change: FolderChange) -> None:
    book(env.root / "a.cbz", 1)
    env.scan()
    copy_renamed(env, "moved", [("a.cbz", "renamed.cbz")])
    check = change.check(env.library_id, "moved")
    job = start_look(env, change, env.library_id, check.id)
    assert run_look(env, job).state is JobState.DONE

    with env.sessions() as session:
        before = len(session.scalars(select(JobRow).where(JobRow.kind == "look_inside")).all())
    looked = change.current(env.library_id)
    assert looked is not None

    again = change.look(env.library_id, looked.id)

    # Its numbers are here already: nothing is queued, and the answer is the same.
    assert again.id == looked.id and again.looking == "done"
    with env.sessions() as session:
        after = len(session.scalars(select(JobRow).where(JobRow.kind == "look_inside")).all())
    assert after == before


def test_a_storage_that_goes_away_fails_the_look(env: Env, change: FolderChange) -> None:
    book(env.root / "a.cbz", 1)
    env.scan()
    moved = copy_renamed(env, "moved", [("a.cbz", "renamed.cbz")])
    check = change.check(env.library_id, "moved")

    def gone(source: Any, limits: Any = None) -> Any:
        # The share is unplugged while the job reads: the file is not the only
        # thing that goes.
        shutil.rmtree(moved)
        raise OSError(errno.EIO, "Input/output error")

    job = start_look(env, change, env.library_id, check.id)
    with pytest.raises(OSError):
        run_look(env, job, open_comic=gone)

    assert env.queue.get(job.id).state is JobState.FAILED
    looked = change.current(env.library_id)
    assert looked is not None
    # Nothing is recorded: the numbers are as the quick check left them.
    assert (looked.looking, looked.found, looked.missing, looked.new_files) == (
        "failed",
        0,
        1,
        1,
    )


def test_a_folder_that_lists_nothing_where_files_were_ends_the_job(
    env: Env, change: FolderChange
) -> None:
    book(env.root / "a.cbz", 1)
    book(env.root / "b.cbz", 2)
    env.scan()
    target = env.settings.libraries_dir / "moved"
    target.mkdir()
    shutil.copy(env.root / "b.cbz", target / "b.cbz")
    shutil.copy(env.root / "a.cbz", target / "renamed.cbz")
    check = change.check(env.library_id, "moved")
    assert (check.found, check.missing, check.new_files) == (1, 1, 1)

    # The share is unmounted and left empty before the job runs.
    for path in target.iterdir():
        path.unlink()

    job = start_look(env, change, env.library_id, check.id)
    with pytest.raises(StorageUnavailable):
        run_look(env, job)

    assert env.queue.get(job.id).state is JobState.FAILED
    looked = change.current(env.library_id)
    assert looked is not None
    # Nothing is recorded: the quick check's good numbers stand, and the button
    # to look again is there.
    assert (looked.looking, looked.found, looked.missing, looked.new_files) == ("failed", 1, 1, 1)


def test_an_empty_folder_that_was_empty_too_is_recorded_as_none_found(
    env: Env, change: FolderChange
) -> None:
    book(env.root / "a.cbz", 1)
    env.scan()
    (env.settings.libraries_dir / "wrong").mkdir()
    check = change.check(env.library_id, "wrong")
    assert (check.found, check.missing, check.new_files, check.usable) == (0, 1, 0, False)

    job = start_look(env, change, env.library_id, check.id)
    assert run_look(env, job).state is JobState.DONE

    looked = change.current(env.library_id)
    assert looked is not None
    assert (looked.looking, looked.found, looked.missing) == ("done", 0, 1)


def test_a_newer_check_makes_an_older_look_write_nothing(env: Env, change: FolderChange) -> None:
    book(env.root / "a.cbz", 1)
    env.scan()
    copy_renamed(env, "moved", [("a.cbz", "renamed.cbz")])
    copy_renamed(env, "temp", [("a.cbz", "else.cbz")])
    older = change.check(env.library_id, "moved")

    job = start_look(env, change, env.library_id, older.id)
    newer = change.check(env.library_id, "temp")

    # The newer check replaced the older one, and its look was cancelled with it.
    assert env.queue.get(job.id).state is JobState.CANCELLED
    run_look(env, job)

    looked = change.current(env.library_id)
    assert looked is not None and looked.id == newer.id
    assert (looked.looking, looked.found, looked.missing) == ("no", 0, 1)


def test_the_switch_cancels_the_look(env: Env, change: FolderChange) -> None:
    book(env.root / "0.cbz", 0)
    book(env.root / "1.cbz", 1)
    env.scan()
    copy_renamed(env, "moved", [("0.cbz", "0.cbz"), ("1.cbz", "renamed.cbz")])
    check = change.check(env.library_id, "moved")
    assert (check.found, check.missing) == (1, 1)
    job = start_look(env, change, env.library_id, check.id)

    switched = False
    real_open = archives.open_comic

    def spy(source: Any, limits: Any = None) -> Any:
        nonlocal switched
        if not switched:
            switched = True
            change.use(env.library_id, check.id)
        return real_open(source, limits)

    # The switch happens while the look is reading: the job is cancelled and
    # writes nothing, and the check is spent by the switch.
    run_look(env, job, open_comic=spy)

    assert env.queue.get(job.id).state is JobState.CANCELLED
    assert change.current(env.library_id) is None
    assert env.library().root_path == "moved"
    assert [job.kind for job, _ in env.queue.latest_scans(5)] == ["scan"]


def test_a_restarted_worker_runs_the_look_again(env: Env, change: FolderChange) -> None:
    book(env.root / "a.cbz", 1)
    book(env.root / "b.cbz", 2)
    env.scan()
    copy_renamed(env, "moved", [("a.cbz", "renamed.cbz"), ("b.cbz", "other.cbz")])
    check = change.check(env.library_id, "moved")
    job = start_look(env, change, env.library_id, check.id)

    def stop(source: Any, limits: Any = None) -> Any:
        raise JobStopped

    # The worker stops mid-look: the job is queued again, using up no attempt.
    run_look(env, job, open_comic=stop)
    again = env.queue.get(job.id)
    assert again is not None and again.state is JobState.QUEUED

    claimed = env.queue.claim(Lane.LONG, "test")
    assert claimed is not None and claimed.id == job.id
    assert run_look(env, claimed).state is JobState.DONE

    looked = change.current(env.library_id)
    assert looked is not None
    assert (looked.looking, looked.found, looked.missing) == ("done", 2, 0)


def test_the_card_and_live_updates_go_on_showing_the_scan(env: Env, change: FolderChange) -> None:
    book(env.root / "a.cbz", 1)
    env.scan()
    copy_renamed(env, "moved", [("a.cbz", "renamed.cbz")])
    check = change.check(env.library_id, "moved")
    start_look(env, change, env.library_id, check.id)
    env.queue.enqueue("scan", {"library_id": env.library_id}, Lane.SCAN)

    # The card follows the library's scan, however many other jobs there are.
    # (The live stream carries every job, and the web app shows only the scans.)
    scans = env.queue.latest_scans(5)
    assert [(job.kind, job.state) for job, _ in scans] == [("scan", JobState.QUEUED)]
