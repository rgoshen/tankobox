"""Adding, changing and removing libraries, and choosing their folders.

A library's ``path`` is relative to the libraries folder, with ``/`` separators; the whole
folder is ``""``. Nothing here changes what is in a library folder, apart from the write test.
"""

import logging
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from tankobox.application.jobs import JobQueue, Lane, cancel_library_jobs
from tankobox.application.ports.folders import FolderUnreadable, LibraryFolders, OutsideLibraries
from tankobox.application.ports.jobs import JobRepositories
from tankobox.application.ports.libraries import (
    LibraryInfo,
    LibraryRepositories,
    LocalLibrary,
    NewLibrary,
)
from tankobox.application.ports.unit_of_work import UnitOfWork
from tankobox.domain.comic import LibraryType
from tankobox.domain.names import is_ignored, is_utf8

log = logging.getLogger(__name__)

_OUTSIDE = "That path is not inside the libraries folder."
_NOT_UTF8 = "That folder's name is not valid UTF-8. Rename it."
_HIDDEN = "Tankobox skips hidden and system folders, so that can't be a library."


class LibraryError(Exception):
    """A request that can't be done. ``reason`` can be shown to the user."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class LibraryNotFound(LibraryError):  # noqa: N818
    def __init__(self) -> None:
        super().__init__("There is no such library.")


class OverlappingLibrary(LibraryError):  # noqa: N818
    pass


class UnusableFolder(LibraryError):  # noqa: N818
    pass


class NothingToConfirm(LibraryError):  # noqa: N818
    def __init__(self) -> None:
        super().__init__("No comics are waiting to be confirmed as gone.")


@dataclass(frozen=True)
class Folder:
    name: str
    path: str


@dataclass(frozen=True)
class FolderListing:
    path: str
    folders: list[Folder]
    # Whether the libraries folder holds any folder at all.
    mounted: bool


def queue_scan(queue: JobQueue, repos: JobRepositories, library_id: int) -> int:
    """Adds a scan of the library, unless one is already waiting.

    ``repos`` must be of a write transaction, which the scan is queued as part of.
    """
    return queue.enqueue_in(
        repos, "scan", {"library_id": library_id}, Lane.SCAN, f"scan:{library_id}"
    )


def _folded(path: Path) -> list[str]:
    return [unicodedata.normalize("NFC", part).casefold() for part in path.parts]


def _same_folder(one: Path, other: Path) -> bool:
    try:
        return one.samefile(other)
    except OSError:
        return False


def _contains(outer: Path, inner: Path) -> bool:
    """True if ``inner`` is ``outer`` or below it. Both are resolved paths.

    The file system is asked whether two spellings are one folder, so this follows its rules on
    case. A folder that is away can't be asked about, and then case is ignored.
    """
    if not (outer.exists() and inner.exists()):
        return _folded(inner)[: len(outer.parts)] == _folded(outer)
    return any(part == outer or _same_folder(part, outer) for part in (inner, *inner.parents))


def _found(repos: LibraryRepositories, library_id: int) -> LibraryInfo:
    info = repos.libraries.find(library_id)
    if info is None:
        raise LibraryNotFound
    return info


class LibraryService:
    def __init__(
        self, uow: UnitOfWork[LibraryRepositories], queue: JobQueue, folders: LibraryFolders
    ) -> None:
        self._uow = uow
        self._queue = queue
        self._folders = folders

    def _resolve(self, path: str) -> tuple[str, Path]:
        """The path tidied, and where it really leads."""
        try:
            target = self._folders.resolve(path)
        except OutsideLibraries:
            raise UnusableFolder(_OUTSIDE) from None
        return "/".join(part for part in path.split("/") if part not in ("", ".")), target

    def _subfolders(self, path: str) -> list[str]:
        try:
            return self._folders.subfolders(path)
        except OutsideLibraries:
            raise UnusableFolder(_OUTSIDE) from None
        except FolderUnreadable as error:
            raise UnusableFolder(error.reason) from None

    def folders(self, path: str) -> FolderListing:
        path, _ = self._resolve(path)
        if not path and not self._folders.root.is_dir():
            return FolderListing("", [], mounted=False)
        names = self._subfolders(path)
        folders = [Folder(name, f"{path}/{name}" if path else name) for name in names]
        return FolderListing(path, folders, mounted=bool(self._subfolders("") if path else names))

    def libraries(self) -> list[LibraryInfo]:
        with self._uow.read() as repos:
            return repos.libraries.all()

    def _refuse_overlap(self, libraries: list[LocalLibrary], path: str) -> None:
        _, target = self._resolve(path)
        for library in libraries:
            other = (self._folders.root / library.root_path).resolve()
            if _contains(other, target) or _contains(target, other):
                raise OverlappingLibrary(
                    f"That folder overlaps the library “{library.name}”."
                    " Libraries can't share folders."
                )

    def _checked_folder(self, typed: str) -> str:
        """Where a new library really is, which is what gets checked and stored."""
        tidied, target = self._resolve(typed)
        relative = target.relative_to(self._folders.root.resolve()).as_posix()
        relative = "" if relative == "." else relative
        if not is_utf8(relative):
            raise UnusableFolder(_NOT_UTF8)
        # As typed, and as it really is: a link can lead into a hidden folder.
        if any(is_ignored(part) for part in f"{tidied}/{relative}".split("/") if part):
            raise UnusableFolder(_HIDDEN)
        return relative

    def add(self, name: str, type: LibraryType, path: str) -> LibraryInfo:
        path = self._checked_folder(path)
        # Refuses a folder that is missing or can't be read.
        self._subfolders(path)
        # Checked before the write test too, so that it isn't run in another library.
        with self._uow.read() as repos:
            checked = repos.libraries.local()
        self._refuse_overlap(checked, path)
        access = self._folders.probe_write(path)
        with self._uow.write() as repos:
            # Again if another request has changed the libraries since, where no more can.
            # Otherwise the file system isn't asked while the database is locked.
            if (current := repos.libraries.local()) != checked:
                self._refuse_overlap(current, path)
            library_id = repos.libraries.add(
                NewLibrary(name, type, path, access.writable, access.reason)
            )
            queue_scan(self._queue, repos, library_id)
            info = _found(repos, library_id)
        log.info("library %d was added", info.id)
        return info

    def update(
        self, library_id: int, name: str | None = None, type: LibraryType | None = None
    ) -> LibraryInfo:
        with self._uow.write() as repos:
            if not repos.libraries.change(library_id, name, type):
                raise LibraryNotFound
            info = _found(repos, library_id)
        return info

    def delete(self, library_id: int) -> None:
        """Removes the library's records. Its files are not touched."""
        with self._uow.write() as repos:
            if not repos.libraries.remove(library_id):
                raise LibraryNotFound
            cancel_library_jobs(repos, library_id)
        log.info("library %d was removed", library_id)

    def request_scan(self, library_id: int) -> int:
        """Queues a scan, and tests writing again in case permissions have been changed."""
        with self._uow.read() as repos:
            where = repos.libraries.location(library_id)
        if where is None:
            raise LibraryNotFound
        # A folder that is away keeps what was last known about it.
        access = self._folders.recheck_write(where)
        with self._uow.write() as repos:
            if not repos.libraries.record_access(library_id, access):
                raise LibraryNotFound
            return queue_scan(self._queue, repos, library_id)

    def confirm_missing(self, library_id: int) -> int:
        """Accepts that the waiting comics are gone, and queues the scan that will mark them.

        The scan looks at the disk again. Only these comics are covered; if others are gone
        by then, it may ask about those.
        """
        with self._uow.write() as repos:
            if not repos.libraries.approve_waiting(library_id):
                if repos.libraries.location(library_id) is None:
                    raise LibraryNotFound
                raise NothingToConfirm
            return queue_scan(self._queue, repos, library_id)
