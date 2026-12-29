"""Checking a library's new folder, and the switch that moves the library to it.

Nothing changes before the switch. The switch is one transaction: the overlap is
checked again, the library's jobs are cancelled, the folder changes, the comics
shown as not found are recorded as confirmed, the library is marked as just
moved, and a scan is queued.

The deeper check, ``look_inside``, is a job of the long lane: it reads only the
files the quick check could not match, for their fingerprints alone, and matches
them by the scanner's own rule. It records its numbers once, at the end.
"""

import logging
from dataclasses import dataclass
from typing import Any, Literal

from tankobox.application.comic_files import check_still_there
from tankobox.application.jobs import (
    UNFINISHED,
    Job,
    JobContext,
    JobQueue,
    Lane,
    cancel_library_jobs,
)
from tankobox.application.libraries import (
    FolderRules,
    LibraryError,
    LibraryNotFound,
    UnusableFolder,
    queue_scan,
)
from tankobox.application.listing import find_comics
from tankobox.application.ports.comics import OpenComic, ToolError, UnreadableComic
from tankobox.application.ports.folder_change import (
    FolderChangeRepositories,
    NewCheck,
    StoredCheck,
)
from tankobox.application.ports.folders import LibraryFolders, LibraryLocation
from tankobox.application.ports.storage import (
    PathOutsideRoot,
    Storages,
    StorageStatus,
    StorageUnavailable,
)
from tankobox.application.ports.unit_of_work import UnitOfWork
from tankobox.domain.folder_check import compare_folder, digest
from tankobox.domain.scan_plan import match_moves

log = logging.getLogger(__name__)

# Where the deeper check of a library's newest check is.
Looking = Literal["no", "running", "done", "failed"]

# The message the job records as it goes through the files.
_MESSAGE = "Looking inside the files"


class CheckOutdated(LibraryError):  # noqa: N818
    def __init__(self) -> None:
        super().__init__("The library or the check has changed. Look at the new numbers.")


class NothingFound(LibraryError):  # noqa: N818
    def __init__(self) -> None:
        super().__init__("None of this library's comics are in that folder.")


@dataclass(frozen=True)
class FolderCheck:
    id: int
    path: str
    # Comics that are not missing.
    total: int
    # Those the quick check found in the new folder.
    found: int
    # Those it could not.
    missing: int
    # Files that are no known comic.
    new_files: int
    usable: bool
    # Where the deeper check is.
    looking: Looking
    # How far its job has got through the files, and how many there are to look at.
    looked_at: int
    to_look_at: int


def _check_of(stored: StoredCheck, job: Job | None = None) -> FolderCheck:
    found = stored.total - len(stored.missing_ids)
    if stored.looked:
        looking: Looking = "done"
    elif stored.job_id is None:
        looking = "no"
    elif job is None or job.state not in UNFINISHED:
        # The job ended without recording, or was pruned: nothing more will come of it.
        looking = "failed"
    else:
        looking = "running"
    return FolderCheck(
        id=stored.id,
        path=stored.root_path,
        total=stored.total,
        found=found,
        missing=len(stored.missing_ids),
        new_files=stored.new_files,
        usable=stored.total == 0 or found > 0,
        looking=looking,
        looked_at=0 if job is None else job.done,
        to_look_at=0 if job is None else job.total,
    )


class FolderChange:
    def __init__(
        self,
        uow: UnitOfWork[FolderChangeRepositories],
        queue: JobQueue,
        folders: LibraryFolders,
        storages: Storages,
    ) -> None:
        self._uow = uow
        self._queue = queue
        self._folders = folders
        self._storages = storages
        self._rules = FolderRules(folders)

    def check(self, library_id: int, path: str) -> FolderCheck:
        """Compares the comics on record with a folder the library does not live in yet.

        The listing decides nothing; it is kept so the switch can be refused if the
        library has changed since, or the check replaced.
        """
        with self._uow.read() as repos:
            info = repos.libraries.find(library_id)
            if info is None:
                raise LibraryNotFound
            where = repos.libraries.location(library_id)
            if where is None:
                raise LibraryNotFound
            others = [
                library for library in repos.libraries.local() if library.root_path != info.path
            ]
            known = [k.comic for k in repos.scans.known(library_id)]
        checked = self._rules.usable(path)
        if checked == info.path:
            raise UnusableFolder("That is the library's folder already.")
        self._rules.refuse_overlap(others, checked)
        try:
            found = list(find_comics(self._storages(LibraryLocation(where.location, checked))))
        except OSError as error:
            raise UnusableFolder(str(error)) from error
        comparison = compare_folder(known, found)
        with self._uow.write() as repos:
            if repos.libraries.find(library_id) is None:
                # The library went away while the folder was being listed.
                raise LibraryNotFound
            older = repos.folder_changes.find(library_id)
            if older is not None and older.job_id is not None:
                # This check replaces it, so its deeper check has nothing left to do.
                repos.jobs.cancel(older.job_id)
            stored = repos.folder_changes.replace(
                NewCheck(
                    library_id=library_id,
                    root_path=checked,
                    total=comparison.total,
                    missing_ids=comparison.missing,
                    new_files=len(comparison.unmatched),
                    digest=digest(known),
                )
            )
        return _check_of(stored)

    def current(self, library_id: int) -> FolderCheck | None:
        """The library's newest check, if it has one."""
        with self._uow.read() as repos:
            if repos.libraries.find(library_id) is None:
                raise LibraryNotFound
        stored, job = self._stored_with_job(library_id)
        return None if stored is None else _check_of(stored, job)

    def look(self, library_id: int, check_id: int) -> FolderCheck:
        """Queues the deeper check of the library's newest check, and says where it is.

        A check already looked inside is answered as it is, and one being looked
        inside is not queued again: its job goes on, and its numbers will be here
        when it ends.
        """
        with self._uow.read() as repos:
            if repos.libraries.find(library_id) is None:
                raise LibraryNotFound
            stored = repos.folder_changes.find(library_id)
            if stored is None or stored.id != check_id:
                raise CheckOutdated
            job = None if stored.job_id is None else self._queue.get(stored.job_id)
        if stored.looked or (job is not None and job.state in UNFINISHED):
            # Its numbers are here already, or will be once its job ends.
            return _check_of(stored, job)
        with self._uow.write() as repos:
            newest = repos.folder_changes.find(library_id)
            if newest is None or newest.id != check_id:
                raise CheckOutdated
            # The job and the check's tie to it are one transaction, so a newer
            # check cannot replace the check in between and leave the job orphaned.
            job_id = self._queue.enqueue_in(
                repos,
                "look_inside",
                {"library_id": library_id, "check_id": check_id},
                Lane.LONG,
                f"look_inside:{check_id}",
            )
            repos.folder_changes.start_looking(check_id, job_id)
        # The answer is of the check as it is after the transaction: the worker can
        # have finished the job by now, and the numbers are written before it ends.
        stored, job = self._stored_with_job(library_id)
        if stored is None:
            # Spent while the job was queued; there are no numbers to answer with.
            raise CheckOutdated
        return _check_of(stored, job)

    def _stored_with_job(self, library_id: int) -> tuple[StoredCheck | None, Job | None]:
        """The library's newest check and its job.

        The two reads share no snapshot: when the job has ended and the check is
        not looked at, the check is read once more, because its numbers are always
        written before the job ends — an answer of "failed" then cannot meet a
        look that worked.
        """

        def read() -> tuple[StoredCheck | None, Job | None]:
            with self._uow.read() as repos:
                stored = repos.folder_changes.find(library_id)
                job = (
                    None
                    if stored is None or stored.job_id is None
                    else self._queue.get(stored.job_id)
                )
            return stored, job

        stored, job = read()
        if (
            stored is not None
            and not stored.looked
            and stored.job_id is not None
            and job is not None
            and job.state not in UNFINISHED
        ):
            stored, job = read()
        return stored, job

    def use(self, library_id: int, check_id: int) -> int:
        """Switches the library to the folder its named check looked at.

        Refuses a check that has been replaced or whose library has changed since,
        and one that found none of the library's comics. The comics it showed as
        not found are recorded as confirmed, so the scan that follows marks them
        without asking again. Returns the scan the switch queued.
        """
        with self._uow.read() as repos:
            info = repos.libraries.find(library_id)
            if info is None:
                raise LibraryNotFound
            stored = repos.folder_changes.find(library_id)
            if stored is None or stored.id != check_id:
                raise CheckOutdated
            others = [
                library for library in repos.libraries.local() if library.root_path != info.path
            ]
        # Refused before the folder is probed, so a probe is never run in another
        # library's folder or in an older check's.
        path = self._rules.usable(stored.root_path)
        self._rules.refuse_overlap(others, path)
        access = self._folders.probe_write(path)
        with self._uow.write() as repos:
            newest = repos.folder_changes.find(library_id)
            if newest is None or newest.id != check_id:
                raise CheckOutdated
            known = [k.comic for k in repos.scans.known(library_id)]
            if digest(known) != newest.digest:
                raise CheckOutdated
            if repos.libraries.find(library_id) is None:
                raise LibraryNotFound
            # Again if another request has changed the libraries since, where no more
            # can. Otherwise the file system isn't asked while the database is locked.
            if (
                current := [
                    library for library in repos.libraries.local() if library.root_path != info.path
                ]
            ) != others:
                self._rules.refuse_overlap(current, path)
            found = newest.total - len(newest.missing_ids)
            if newest.total > 0 and found == 0:
                raise NothingFound
            cancel_library_jobs(repos, library_id)
            repos.folder_changes.move(library_id, path, access, newest.missing_ids)
            job_id = queue_scan(self._queue, repos, library_id)
        log.info("library %d switched to its checked folder", library_id)
        return job_id


def look_inside(
    ctx: JobContext,
    payload: dict[str, Any],
    *,
    uow: UnitOfWork[FolderChangeRepositories],
    open_comic: OpenComic,
    storages: Storages,
) -> None:
    """The ``look_inside`` job: matches, by their pages, the files the quick check
    could not.

    It lists and compares the folder again, then reads the files that answer no comic
    one at a time, for the fingerprint alone — no cover, no metadata — and matches
    them with the scanner's own rule: one file and one comic with the same pages.
    A file that is not a readable comic is passed over. A storage that fails ends the
    job with nothing recorded. The numbers are written once, at the end, and only
    while the check is still the library's newest.
    """
    library_id: int = payload["library_id"]
    check_id: int = payload["check_id"]
    with uow.read() as repos:
        stored = repos.folder_changes.find(library_id)
        if stored is None or stored.id != check_id:
            # Replaced or spent while the job waited; its newer check answers for itself.
            return
        where = repos.libraries.location(library_id)
        records = list(repos.scans.known(library_id))
    if where is None:
        # Removing the library cancels its jobs; this one has nothing left to do.
        log.warning(
            "library %d is gone while its check %d was being looked inside", library_id, check_id
        )
        return

    storage = storages(LibraryLocation(where.location, stored.root_path))
    # A storage that cannot be listed ends the job here, with nothing recorded.
    found = list(find_comics(storage))
    if not found and (stored.total - len(stored.missing_ids) > 0 or stored.new_files > 0):
        # A folder that lists nothing where the quick check saw files is a share
        # that is not there, as a scan calls it offline: the job ends as for a
        # storage that failed, with nothing recorded.
        raise StorageUnavailable("The folder listed nothing where the quick check saw files.")
    comparison = compare_folder([k.comic for k in records], found)
    fingerprints = {k.comic.id: k.fingerprint for k in records}
    # The comics not found that have pages to match by. One never read has none,
    # so only the quick check can find it.
    left: dict[int, str] = {}
    for comic_id in comparison.missing:
        fingerprint = fingerprints.get(comic_id)
        if fingerprint is not None:
            left[comic_id] = fingerprint
    unmatched = comparison.unmatched
    ctx.progress(0, len(unmatched), _MESSAGE)
    new: dict[str, str] = {}
    for done, file in enumerate(unmatched, start=1):
        ctx.raise_if_cancelled()
        try:
            with open_comic(storage.source(file.disk_path)) as comic:
                new[file.relative_path] = comic.fingerprint()
        except PathOutsideRoot:
            # A path that leads outside the library is passed over.
            pass
        except UnreadableComic:
            # A share that drops can make a good file look cut off, so the file is
            # opened again: the error of the storage is seen, not passed over.
            check_still_there(storage, file.disk_path)
        except OSError:
            # The file may simply not be readable — a mode 000, or one that went
            # since the listing. The job ends only if the storage has gone away,
            # as the design says a storage failure ends it.
            if storage.check() is not StorageStatus.OK:
                raise
            log.warning(
                "passed over %s of check %d: it could not be read",
                file.relative_path,
                check_id,
            )
        except MemoryError:
            log.warning(
                "passed over %s of check %d: it could not be read for want of memory",
                file.relative_path,
                check_id,
            )
        except ToolError as error:
            # A program Tankobox needs, or a fault of ours: the scanner's own reading
            # passes a file over per file, and so does this. The job goes on.
            log.warning("passed over %s of check %d: %s", file.relative_path, check_id, error)
        ctx.progress(done, len(unmatched), _MESSAGE)
    moves = match_moves(new, left, {})
    matched = set(moves.values())
    result = NewCheck(
        library_id=library_id,
        root_path=stored.root_path,
        total=comparison.total,
        missing_ids=[comic_id for comic_id in comparison.missing if comic_id not in matched],
        new_files=len(unmatched) - len(moves),
        # The digest of the comics these numbers were worked out from, which is
        # not the check's if a scan has added or changed one since.
        digest=digest([k.comic for k in records]),
    )
    with uow.write() as repos:
        ctx.raise_if_cancelled_in(repos)
        if not repos.folder_changes.record_looked(check_id, result):
            # The check was replaced while it was being looked inside.
            log.info("check %d was replaced while it was being looked inside", check_id)
