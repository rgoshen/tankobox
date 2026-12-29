"""Checking a library's new folder, and the switch that moves the library to it.

Nothing changes before the switch. The switch is one transaction: the overlap is
checked again, the library's jobs are cancelled, the folder changes, the comics
shown as not found are recorded as confirmed, the library is marked as just
moved, and a scan is queued.
"""

import logging
from dataclasses import dataclass

from tankobox.application.jobs import JobQueue, cancel_library_jobs
from tankobox.application.libraries import (
    FolderRules,
    LibraryError,
    LibraryNotFound,
    UnusableFolder,
    queue_scan,
)
from tankobox.application.listing import find_comics
from tankobox.application.ports.folder_change import (
    FolderChangeRepositories,
    NewCheck,
    StoredCheck,
)
from tankobox.application.ports.folders import LibraryFolders, LibraryLocation
from tankobox.application.ports.storage import Storages
from tankobox.application.ports.unit_of_work import UnitOfWork
from tankobox.domain.folder_check import compare_folder, digest

log = logging.getLogger(__name__)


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


def _check_of(stored: StoredCheck) -> FolderCheck:
    found = stored.total - len(stored.missing_ids)
    return FolderCheck(
        id=stored.id,
        path=stored.root_path,
        total=stored.total,
        found=found,
        missing=len(stored.missing_ids),
        new_files=stored.new_files,
        usable=stored.total == 0 or found > 0,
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
            stored = repos.folder_changes.find(library_id)
        return None if stored is None else _check_of(stored)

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
