"""Adding, changing and removing libraries, and choosing their folders.

A library's ``path`` is relative to the libraries folder, with ``/`` separators; the whole
folder is ``""``. Nothing here changes what is in a library folder, apart from the write test.
"""

import logging
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy import and_, func, select, text
from sqlalchemy.orm import Session, sessionmaker

from tankobox.application.jobs import JobQueue, Lane, cancel_library_jobs
from tankobox.domain.comic import FileStatus, LibraryStatus, LibraryType
from tankobox.infrastructure.db import write_transaction
from tankobox.infrastructure.safe_path import PathOutsideRoot, resolve_inside
from tankobox.infrastructure.storage import (
    LocalStorage,
    StorageStatus,
    StorageUnavailable,
    is_ignored,
    is_utf8,
    storage_for,
)
from tankobox.infrastructure.tables import Comic, Library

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
class LibraryInfo:
    id: int
    name: str
    type: LibraryType
    path: str
    status: LibraryStatus
    writable: bool
    writable_reason: str | None
    comic_count: int
    # Comics a scan found gone, waiting for the user to confirm it.
    pending_missing: int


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


def queue_scan(queue: JobQueue, session: Session, library_id: int) -> int:
    """Adds a scan of the library as part of ``session``, unless one is already waiting."""
    return queue.enqueue(
        "scan", {"library_id": library_id}, Lane.SCAN, f"scan:{library_id}", session=session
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


def _infos(session: Session, library_id: int | None = None) -> list[LibraryInfo]:
    counted = and_(Comic.library_id == Library.id, Comic.file_status != FileStatus.MISSING)
    query = (
        select(Library, func.count(Comic.id))
        .outerjoin(Comic, counted)
        .group_by(Library.id)
        .order_by(Library.id)
    )
    if library_id is not None:
        query = query.where(Library.id == library_id)
    return [
        LibraryInfo(
            row.id,
            row.name,
            row.type,
            row.root_path,
            row.status,
            row.writable,
            row.writable_reason,
            count,
            row.pending_missing,
        )
        for row, count in session.execute(query)
    ]


def _row(session: Session, library_id: int) -> Library:
    row = session.get(Library, library_id)
    if row is None:
        raise LibraryNotFound
    return row


class LibraryService:
    """``storage_for`` reaches the files of a library that exists. The folder picker, and a folder
    that is about to be a library, have no library record yet, so they are asked about with
    ``LocalStorage``. That is about the local libraries folder only; another kind of storage needs
    its own way of choosing a folder.
    """

    def __init__(
        self, sessions: sessionmaker[Session], queue: JobQueue, libraries_dir: Path
    ) -> None:
        self._sessions = sessions
        self._queue = queue
        self._root = libraries_dir

    def _resolve(self, path: str) -> tuple[str, Path]:
        """The path tidied, and where it really leads."""
        try:
            target = resolve_inside(self._root, path)
        except PathOutsideRoot:
            raise UnusableFolder(_OUTSIDE) from None
        return "/".join(part for part in path.split("/") if part not in ("", ".")), target

    def _subfolders(self, path: str) -> list[str]:
        try:
            return LocalStorage(self._root).folders(path)
        except PathOutsideRoot:
            raise UnusableFolder(_OUTSIDE) from None
        except StorageUnavailable as error:
            raise UnusableFolder(error.reason) from None

    def folders(self, path: str) -> FolderListing:
        path, _ = self._resolve(path)
        if not path and not self._root.is_dir():
            return FolderListing("", [], mounted=False)
        names = self._subfolders(path)
        folders = [Folder(name, f"{path}/{name}" if path else name) for name in names]
        return FolderListing(path, folders, mounted=bool(self._subfolders("") if path else names))

    def libraries(self) -> list[LibraryInfo]:
        with self._sessions() as session:
            return _infos(session)

    def _local_libraries(self, session: Session) -> list[tuple[str, str]]:
        """The name and path of every library in the libraries folder."""
        query = (
            select(Library.name, Library.root_path)
            .where(Library.location == "local")
            .order_by(Library.id)
        )
        return [(name, path) for name, path in session.execute(query)]

    def _refuse_overlap(self, libraries: list[tuple[str, str]], path: str) -> None:
        _, target = self._resolve(path)
        for name, root_path in libraries:
            other = (self._root / root_path).resolve()
            if _contains(other, target) or _contains(target, other):
                raise OverlappingLibrary(
                    f"That folder overlaps the library “{name}”. Libraries can't share folders."
                )

    def _checked_folder(self, typed: str) -> str:
        """Where a new library really is, which is what gets checked and stored."""
        tidied, target = self._resolve(typed)
        relative = target.relative_to(self._root.resolve()).as_posix()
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
        with self._sessions() as session:
            checked = self._local_libraries(session)
        self._refuse_overlap(checked, path)
        access = LocalStorage(self._root / path, within=self._root).probe_write()
        with write_transaction(self._sessions) as session:
            # Again if another request has changed the libraries since, where no more can.
            # Otherwise the file system isn't asked while the database is locked.
            if (current := self._local_libraries(session)) != checked:
                self._refuse_overlap(current, path)
            row = Library(
                name=name,
                type=type,
                root_path=path,
                writable=access.writable,
                writable_reason=access.reason,
            )
            session.add(row)
            session.flush()
            queue_scan(self._queue, session, row.id)
            (info,) = _infos(session, row.id)
        log.info("library %d was added", info.id)
        return info

    def update(
        self, library_id: int, name: str | None = None, type: LibraryType | None = None
    ) -> LibraryInfo:
        with write_transaction(self._sessions) as session:
            row = _row(session, library_id)
            row.name = name or row.name
            row.type = type or row.type
            session.flush()
            (info,) = _infos(session, library_id)
        return info

    def delete(self, library_id: int) -> None:
        """Removes the library's records. Its files are not touched."""
        with write_transaction(self._sessions) as session:
            row = _row(session, library_id)
            cancel_library_jobs(session, library_id)
            # The search table can't cascade, and comic ids are used again.
            session.execute(
                text(
                    "DELETE FROM comic_search WHERE rowid IN"
                    " (SELECT id FROM comic WHERE library_id = :id)"
                ),
                {"id": library_id},
            )
            session.delete(row)
        log.info("library %d was removed", library_id)

    def request_scan(self, library_id: int) -> int:
        """Queues a scan, and tests writing again in case permissions have been changed."""
        with self._sessions() as session:
            storage = storage_for(_row(session, library_id), self._root)
        # A folder that is away keeps what was last known about it.
        access = storage.probe_write() if storage.check() is StorageStatus.OK else None
        with write_transaction(self._sessions) as session:
            row = _row(session, library_id)
            if access is not None:
                row.writable, row.writable_reason = access.writable, access.reason
            return queue_scan(self._queue, session, library_id)

    def confirm_missing(self, library_id: int) -> int:
        """Accepts that the waiting comics are gone, and queues the scan that will mark them.

        The scan looks at the disk again. Only these comics are covered; if others are gone
        by then, it may ask about those.
        """
        with write_transaction(self._sessions) as session:
            row = _row(session, library_id)
            if not row.pending_missing:
                raise NothingToConfirm
            row.approved_ids = row.waiting_ids
            return queue_scan(self._queue, session, library_id)
