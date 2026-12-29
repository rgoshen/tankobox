"""The newest check of each library's new folder, and the switch that spends it.
Every method works in the caller's transaction."""

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from tankobox.application.ports.folder_change import NewCheck, StoredCheck
from tankobox.application.ports.folders import WriteAccess
from tankobox.domain.comic import LibraryStatus
from tankobox.infrastructure.tables import Library, LibraryCheck


def _stored(row: LibraryCheck) -> StoredCheck:
    return StoredCheck(
        library_id=row.library_id,
        root_path=row.root_path,
        total=row.total,
        missing_ids=list(row.missing_ids),
        new_files=row.new_files,
        digest=row.digest,
        id=row.id,
        looked=row.looked,
        job_id=row.job_id,
    )


class SqliteFolderChanges:
    def __init__(self, session: Session) -> None:
        self._session = session

    def find(self, library_id: int) -> StoredCheck | None:
        row = self._session.scalar(
            select(LibraryCheck).where(LibraryCheck.library_id == library_id)
        )
        return None if row is None else _stored(row)

    def replace(self, check: NewCheck) -> StoredCheck:
        self._session.execute(
            delete(LibraryCheck).where(LibraryCheck.library_id == check.library_id)
        )
        row = LibraryCheck(
            library_id=check.library_id,
            root_path=check.root_path,
            total=check.total,
            missing_ids=list(check.missing_ids),
            new_files=check.new_files,
            digest=check.digest,
            looked=False,
            job_id=None,
        )
        self._session.add(row)
        self._session.flush()
        return _stored(row)

    def start_looking(self, check_id: int, job_id: int) -> None:
        row = self._session.scalar(select(LibraryCheck).where(LibraryCheck.id == check_id))
        if row is not None:
            row.job_id = job_id

    def record_looked(self, check_id: int, result: NewCheck) -> bool:
        row = self._session.scalar(select(LibraryCheck).where(LibraryCheck.id == check_id))
        if row is None:
            return False
        # The deeper check's numbers are a check of their own, under an id no
        # check has had before: a window still showing the quick numbers is
        # refused as outdated, and shows the new ones instead of switching with
        # numbers the person was never shown.
        job_id = row.job_id
        self._session.execute(delete(LibraryCheck).where(LibraryCheck.id == check_id))
        self._session.add(
            LibraryCheck(
                library_id=result.library_id,
                root_path=result.root_path,
                total=result.total,
                missing_ids=list(result.missing_ids),
                new_files=result.new_files,
                digest=result.digest,
                looked=True,
                job_id=job_id,
            )
        )
        return True

    def move(
        self, library_id: int, root_path: str, access: WriteAccess, confirmed: list[int]
    ) -> None:
        library = self._session.get_one(Library, library_id)
        library.root_path = root_path
        library.writable, library.writable_reason = access.writable, access.reason
        library.status = LibraryStatus.ONLINE
        library.just_moved = True
        library.waiting_ids = list(confirmed)
        library.approved_ids = list(confirmed)
        library.pending_missing = 0
        library.unread_files = {}
        self._session.execute(delete(LibraryCheck).where(LibraryCheck.library_id == library_id))
