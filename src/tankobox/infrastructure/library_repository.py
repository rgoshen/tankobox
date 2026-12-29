"""The libraries' table. Every method works in the caller's transaction."""

from sqlalchemy import ColumnElement, and_, func, select
from sqlalchemy.orm import Session

from tankobox.application.ports.folders import LibraryLocation, WriteAccess
from tankobox.application.ports.libraries import LibraryInfo, LocalLibrary, NewLibrary
from tankobox.domain.comic import FileStatus, LibraryType
from tankobox.infrastructure.tables import Comic, Library


class SqliteLibraries:
    def __init__(self, session: Session) -> None:
        self._session = session

    def all(self) -> list[LibraryInfo]:
        return self._infos()

    def find(self, library_id: int) -> LibraryInfo | None:
        return next(iter(self._infos(Library.id == library_id)), None)

    def _infos(self, *wanted: ColumnElement[bool]) -> list[LibraryInfo]:
        counted = and_(Comic.library_id == Library.id, Comic.file_status != FileStatus.MISSING)
        query = (
            select(Library, func.count(Comic.id))
            .outerjoin(Comic, counted)
            .where(*wanted)
            .group_by(Library.id)
            .order_by(Library.id)
        )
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
            for row, count in self._session.execute(query)
        ]

    def _row(self, library_id: int) -> Library | None:
        return self._session.get(Library, library_id)

    def location(self, library_id: int) -> LibraryLocation | None:
        row = self._row(library_id)
        return None if row is None else LibraryLocation(row.location, row.root_path)

    def local(self) -> list[LocalLibrary]:
        query = (
            select(Library.name, Library.root_path)
            .where(Library.location == "local")
            .order_by(Library.id)
        )
        return [LocalLibrary(name, path) for name, path in self._session.execute(query)]

    def add(self, library: NewLibrary) -> int:
        row = Library(
            name=library.name,
            type=library.type,
            root_path=library.root_path,
            writable=library.writable,
            writable_reason=library.writable_reason,
        )
        self._session.add(row)
        self._session.flush()
        return row.id

    def change(self, library_id: int, name: str | None, type: LibraryType | None) -> bool:
        row = self._row(library_id)
        if row is None:
            return False
        row.name = name or row.name
        row.type = type or row.type
        self._session.flush()
        return True

    def record_access(self, library_id: int, access: WriteAccess | None) -> bool:
        row = self._row(library_id)
        if row is None:
            return False
        if access is not None:
            row.writable, row.writable_reason = access.writable, access.reason
            self._session.flush()
        return True

    def approve_waiting(self, library_id: int) -> bool:
        row = self._row(library_id)
        if row is None or not row.pending_missing:
            return False
        # Added to the approvals, not replacing them: the approvals a scan kept are
        # not in waiting_ids, and replacing them would drop the very confirmations
        # it could not spend.
        row.approved_ids = sorted(set(row.approved_ids) | set(row.waiting_ids))
        self._session.flush()
        return True

    def remove(self, library_id: int) -> bool:
        row = self._row(library_id)
        if row is None:
            return False
        self._session.delete(row)
        self._session.flush()
        return True
