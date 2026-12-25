"""How the SQLite unit of work locks, and what it raises when it can't."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, event
from sqlalchemy.exc import IntegrityError, OperationalError

from tankobox.application.ports.unit_of_work import (
    DatabaseBusy,
    DatabaseFull,
    DatabaseUnavailable,
)
from tankobox.infrastructure.db import session_factory, upgrade
from tankobox.infrastructure.unit_of_work import SqliteUnitOfWork


@pytest.fixture
def uow(engine: Engine) -> SqliteUnitOfWork:
    upgrade(engine)

    def impatient(connection: Any, record: Any) -> None:
        connection.execute("PRAGMA busy_timeout=20")

    event.listen(engine, "connect", impatient)
    engine.dispose()
    return SqliteUnitOfWork(session_factory(engine))


@pytest.fixture
def other(uow: SqliteUnitOfWork, tmp_path: Path) -> Iterator[sqlite3.Connection]:
    """Another process's connection to the same database."""
    with closing(sqlite3.connect(tmp_path / "tankobox.db", timeout=0.02)) as connection:
        yield connection


def test_a_write_holds_the_lock_from_the_start(
    uow: SqliteUnitOfWork, other: sqlite3.Connection
) -> None:
    with uow.write(), pytest.raises(sqlite3.OperationalError, match="locked"):
        other.execute("BEGIN IMMEDIATE")


def test_a_write_that_cannot_start_is_busy(
    uow: SqliteUnitOfWork, other: sqlite3.Connection
) -> None:
    other.execute("BEGIN IMMEDIATE")

    with pytest.raises(DatabaseBusy), uow.write():
        pytest.fail("the transaction began")


def test_a_statement_that_meets_a_lock_is_busy(
    uow: SqliteUnitOfWork, other: sqlite3.Connection
) -> None:
    # A reader is only shut out of a WAL database by a connection that locks it exclusively.
    other.execute("PRAGMA locking_mode=EXCLUSIVE")
    other.execute("BEGIN EXCLUSIVE")
    other.execute("DELETE FROM setting")

    with pytest.raises(DatabaseBusy), uow.read() as repos:
        repos.admins.exists()


def test_a_commit_that_meets_a_lock_is_busy(
    uow: SqliteUnitOfWork, monkeypatch: pytest.MonkeyPatch
) -> None:
    def locked(session: object) -> None:
        raise OperationalError("COMMIT", None, sqlite3.OperationalError("database is locked"))

    monkeypatch.setattr("sqlalchemy.orm.Session.commit", locked)

    with pytest.raises(DatabaseBusy), uow.write() as repos:
        repos.setup_code.store("code")

    with uow.read() as repos:
        assert repos.setup_code.stored_hash() is None


def test_any_other_database_fault_is_unavailable_but_not_busy(
    uow: SqliteUnitOfWork, other: sqlite3.Connection
) -> None:
    other.execute("DROP TABLE admin")
    other.commit()

    with pytest.raises(DatabaseUnavailable) as raised, uow.read() as repos:
        repos.admins.exists()

    assert not isinstance(raised.value, DatabaseBusy)
    assert isinstance(raised.value.__cause__, OperationalError)
    assert "no such table" in str(raised.value.__cause__)


def test_a_write_that_the_database_refuses_is_unavailable(
    uow: SqliteUnitOfWork, engine: Engine
) -> None:
    def read_only(connection: Any, record: Any) -> None:
        connection.execute("PRAGMA query_only=ON")

    event.listen(engine, "connect", read_only)
    engine.dispose()

    with pytest.raises(DatabaseUnavailable) as raised, uow.write() as repos:
        repos.setup_code.store("a-secret-hash")

    assert not isinstance(raised.value, DatabaseBusy)
    assert str(raised.value) == ""
    assert "a-secret-hash" not in str(raised.value.__cause__)


@pytest.mark.parametrize("error", [KeyError("mine"), IntegrityError("INSERT", None, Exception())])
def test_other_exceptions_pass_through(uow: SqliteUnitOfWork, error: Exception) -> None:
    with pytest.raises(type(error)) as raised, uow.write():
        raise error

    assert raised.value is error


def test_a_database_that_cannot_grow_is_full(uow: SqliteUnitOfWork, engine: Engine) -> None:
    def no_more_pages(connection: Any, record: Any) -> None:
        pages = connection.execute("PRAGMA page_count").fetchone()[0]
        connection.execute(f"PRAGMA max_page_count={pages}")

    event.listen(engine, "connect", no_more_pages)
    engine.dispose()

    with pytest.raises(DatabaseFull) as raised, uow.write() as repos:
        repos.setup_code.store("x" * 100_000)

    assert not isinstance(raised.value, DatabaseBusy)
    assert "full" in str(raised.value.__cause__)
