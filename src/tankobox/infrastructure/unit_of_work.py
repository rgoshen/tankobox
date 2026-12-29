"""The unit of work on SQLite."""

from collections.abc import Iterator
from contextlib import contextmanager

from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from tankobox.application.ports.unit_of_work import (
    DatabaseBusy,
    DatabaseFull,
    DatabaseUnavailable,
)
from tankobox.infrastructure.catalog_repository import SqliteCatalog
from tankobox.infrastructure.comic_file_repository import SqliteComicFiles
from tankobox.infrastructure.db import is_locked, write_transaction
from tankobox.infrastructure.folder_change_repository import SqliteFolderChanges
from tankobox.infrastructure.job_repository import SqliteJobItems, SqliteJobs, SqliteWorker
from tankobox.infrastructure.library_repository import SqliteLibraries
from tankobox.infrastructure.login_repositories import (
    SqliteAdmins,
    SqliteLoginSessions,
    SqliteSetupCode,
)
from tankobox.infrastructure.scan_repository import SqliteScans
from tankobox.infrastructure.search_index import SqliteSearchIndex


class SqliteRepositories:
    """The repositories of whatever transaction ``session`` is in."""

    def __init__(self, session: Session) -> None:
        self.admins = SqliteAdmins(session)
        self.login_sessions = SqliteLoginSessions(session)
        self.setup_code = SqliteSetupCode(session)
        self.jobs = SqliteJobs(session)
        self.job_items = SqliteJobItems(session)
        self.worker = SqliteWorker(session)
        self.libraries = SqliteLibraries(session)
        self.catalog = SqliteCatalog(session)
        self.search_index = SqliteSearchIndex(session)
        self.comic_files = SqliteComicFiles(session)
        self.scans = SqliteScans(session)
        self.folder_changes = SqliteFolderChanges(session)


@contextmanager
def _database_errors() -> Iterator[None]:
    """Turns the errors of a database that can't do something now into the application's own."""
    try:
        yield
    except OperationalError as error:
        if is_locked(error):
            raise DatabaseBusy from error
        # SQLite's "database or disk is full".
        if "full" in str(error.orig):
            raise DatabaseFull from error
        raise DatabaseUnavailable from error


class SqliteUnitOfWork:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    @contextmanager
    def read(self) -> Iterator[SqliteRepositories]:
        with _database_errors(), self._sessions() as session:
            yield SqliteRepositories(session)

    @contextmanager
    def write(self) -> Iterator[SqliteRepositories]:
        with _database_errors(), write_transaction(self._sessions) as session:
            yield SqliteRepositories(session)
