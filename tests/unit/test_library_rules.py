"""The libraries' rules, with the database kept in memory.

The folders are real, as whether two paths are one folder is a question for the file system.
What the API answers is tested in ``integration/test_libraries_api.py``.
"""

from dataclasses import replace
from pathlib import Path

import pytest

from memory_uow import MemoryUnitOfWork
from tankobox.application.jobs import JobQueue, JobState, Lane
from tankobox.application.libraries import (
    LibraryNotFound,
    LibraryService,
    NothingToConfirm,
    OverlappingLibrary,
    UnusableFolder,
)
from tankobox.application.ports.folders import LibraryLocation, WriteAccess
from tankobox.domain.comic import LibraryType
from tankobox.infrastructure.library_folders import LocalLibraryFolders


class Folders(LocalLibraryFolders):
    """Fails a write test made while a transaction is open."""

    def __init__(self, root: Path, uow: MemoryUnitOfWork) -> None:
        super().__init__(root)
        self._uow = uow

    def probe_write(self, path: str) -> WriteAccess:
        assert not self._uow.active
        return super().probe_write(path)

    def recheck_write(self, library: LibraryLocation) -> WriteAccess | None:
        assert not self._uow.active
        return super().recheck_write(library)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    for folder in ("a/inner", "ab", "b", ".hidden"):
        (tmp_path / folder).mkdir(parents=True)
    return tmp_path


@pytest.fixture
def uow() -> MemoryUnitOfWork:
    return MemoryUnitOfWork()


@pytest.fixture
def queue(uow: MemoryUnitOfWork) -> JobQueue:
    return JobQueue(uow)


@pytest.fixture
def service(uow: MemoryUnitOfWork, queue: JobQueue, root: Path) -> LibraryService:
    return LibraryService(uow, queue, Folders(root, uow))


def add(service: LibraryService, path: str) -> int:
    return service.add(path, LibraryType.COMICS, path).id


@pytest.mark.parametrize("path", ["a", "a/inner", ""])
def test_libraries_may_not_share_folders(service: LibraryService, path: str) -> None:
    add(service, "a")

    with pytest.raises(OverlappingLibrary, match="“a”"):
        add(service, path)
    assert len(service.libraries()) == 1


def test_a_name_that_only_starts_alike_is_another_folder(service: LibraryService) -> None:
    add(service, "a")
    add(service, "ab")

    assert [library.path for library in service.libraries()] == ["a", "ab"]


def test_a_folder_that_is_away_is_compared_without_case(
    service: LibraryService, root: Path
) -> None:
    add(service, "a/inner")
    (root / "a" / "inner").rmdir()
    (root / "a").rmdir()
    # Only the parent comes back, under another spelling: the library stays away.
    (root / "A").mkdir()

    with pytest.raises(OverlappingLibrary):
        add(service, "A")


@pytest.mark.parametrize("path", [".hidden", "missing", "../elsewhere"])
def test_a_folder_that_cannot_be_a_library_is_refused(service: LibraryService, path: str) -> None:
    with pytest.raises(UnusableFolder):
        add(service, path)
    assert service.libraries() == []


def test_adding_queues_a_scan_or_adds_nothing(
    service: LibraryService, queue: JobQueue, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*args: object, **kwargs: object) -> int:
        raise RuntimeError("the queue is broken")

    with monkeypatch.context() as patch:
        patch.setattr(queue, "enqueue_in", fail)
        with pytest.raises(RuntimeError):
            add(service, "a")
        assert service.libraries() == []

    library_id = add(service, "a")

    (job,) = queue.summaries(10)
    assert (job.kind, job.library_id, job.state) == ("scan", library_id, JobState.QUEUED)


def test_removing_cancels_the_librarys_jobs_and_no_others(
    service: LibraryService, queue: JobQueue, root: Path
) -> None:
    library_id, other = add(service, "a"), add(service, "b")

    service.delete(library_id)

    states = {job.library_id: job.state for job in queue.summaries(10)}
    # The job with no library is the one that will remove the covers.
    assert states == {
        library_id: JobState.CANCELLED,
        other: JobState.QUEUED,
        None: JobState.QUEUED,
    }
    assert [library.id for library in service.libraries()] == [other]
    assert (root / "a" / "inner").is_dir()
    with pytest.raises(LibraryNotFound):
        service.delete(library_id)


def test_asking_for_a_scan_tests_writing_again(
    service: LibraryService, queue: JobQueue, uow: MemoryUnitOfWork
) -> None:
    library_id = add(service, "a")
    library = uow.committed.libraries[library_id]
    library.new = replace(library.new, writable=False, writable_reason="It was read-only.")
    (waiting,) = queue.summaries(10)

    job_id = service.request_scan(library_id)

    assert job_id == waiting.id
    (info,) = service.libraries()
    assert (info.writable, info.writable_reason) == (True, None)
    with pytest.raises(LibraryNotFound):
        service.request_scan(library_id + 1)


def test_a_folder_that_is_away_keeps_its_last_known_access(
    service: LibraryService, root: Path
) -> None:
    library_id = add(service, "a")
    (root / "a" / "inner").rmdir()
    (root / "a").rmdir()

    service.request_scan(library_id)

    (info,) = service.libraries()
    assert (info.writable, info.writable_reason) == (True, None)


def test_only_waiting_comics_are_approved(
    service: LibraryService, queue: JobQueue, uow: MemoryUnitOfWork
) -> None:
    library_id = add(service, "a")
    with pytest.raises(NothingToConfirm):
        service.confirm_missing(library_id)
    with pytest.raises(LibraryNotFound):
        service.confirm_missing(library_id + 1)
    library = uow.committed.libraries[library_id]
    library.waiting_ids, library.pending_missing = [3, 5], 2
    first = queue.claim(Lane.SCAN, "w")
    assert first is not None

    job_id = service.confirm_missing(library_id)

    assert uow.committed.libraries[library_id].approved_ids == [3, 5]
    assert job_id != first.id


def test_a_folder_replaced_by_a_link_outside_while_it_is_checked_is_refused(
    uow: MemoryUnitOfWork, queue: JobQueue, root: Path
) -> None:
    class Swapped(Folders):
        def subfolders(self, path: str) -> list[str]:
            names = super().subfolders(path)
            (root / "b").rmdir()
            (root / "b").symlink_to(root.parent)
            return names

    service = LibraryService(uow, queue, Swapped(root, uow))

    with pytest.raises(UnusableFolder, match="libraries folder"):
        add(service, "b")
    assert service.libraries() == []
