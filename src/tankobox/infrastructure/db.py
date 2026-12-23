"""The SQLite database: connections, sessions and schema upgrades."""

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import URL, Engine, create_engine, event
from sqlalchemy.engine.interfaces import DBAPIConnection
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import ConnectionPoolEntry


def make_engine(path: Path) -> Engine:
    # Values in a statement can be secrets, and errors that quote them end up in the log.
    engine = create_engine(URL.create("sqlite", database=str(path)), hide_parameters=True)
    event.listen(engine, "connect", _set_pragmas)
    return engine


def _set_pragmas(connection: DBAPIConnection, record: ConnectionPoolEntry) -> None:
    cursor = connection.cursor()
    cursor.execute("PRAGMA busy_timeout=5000")
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


def session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(engine)


@contextmanager
def write_transaction(sessions: sessionmaker[Session]) -> Iterator[Session]:
    """A short transaction that holds the write lock from its first statement.

    What it reads therefore can't be changed by another process before it writes.
    """
    with sessions() as session:
        session.connection().exec_driver_sql("BEGIN IMMEDIATE")
        yield session
        session.commit()


def is_locked(error: OperationalError) -> bool:
    """Whether it failed only because another connection holds the database."""
    return "locked" in str(error.orig)


def migrations_dir() -> Path:
    """Inside the package when installed from a wheel, else at the top of the repository."""
    package = Path(__file__).parents[1]
    installed = package / "migrations"
    return installed if installed.is_dir() else package.parents[1] / "migrations"


def upgrade(engine: Engine) -> None:
    """Brings the schema up to date in one transaction, so a failure changes nothing."""
    config = Config()
    # The config treats % as the start of a placeholder.
    config.set_main_option("script_location", str(migrations_dir()).replace("%", "%%"))
    with engine.connect() as connection:
        # This connection has settings of its own, so it is closed rather than reused.
        connection.detach()
        # Rebuilding a table drops the old one, which with foreign keys on would delete
        # every row that points at it. The setting can't change inside a transaction.
        connection.exec_driver_sql("PRAGMA foreign_keys=OFF")
        # sqlite3 doesn't start a transaction before schema changes by itself.
        connection.exec_driver_sql("BEGIN IMMEDIATE")
        config.attributes["connection"] = connection
        command.upgrade(config, "head")
        if connection.exec_driver_sql("PRAGMA foreign_key_check").first():
            raise RuntimeError("the upgrade would leave rows pointing at nothing")
        connection.commit()
