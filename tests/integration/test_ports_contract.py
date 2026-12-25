"""What every unit of work does, run against SQLite and the in-memory version."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, event
from sqlalchemy.exc import StatementError

from memory_uow import MemoryUnitOfWork
from tankobox.application.ports.login import LoginRepositories, SessionRecord
from tankobox.application.ports.unit_of_work import DatabaseBusy, UnitOfWork
from tankobox.infrastructure.db import session_factory, upgrade
from tankobox.infrastructure.unit_of_work import SqliteUnitOfWork

NOW = datetime(2026, 1, 1, tzinfo=UTC)
LATER = NOW + timedelta(days=1)
# What a refused value raises: SQLAlchemy wraps SQLite's refusals, and memory raises its own.
REFUSED = (StatementError, ValueError)


@pytest.fixture(params=["sqlite", "memory"])
def uow(request: pytest.FixtureRequest) -> UnitOfWork[LoginRepositories]:
    if request.param == "memory":
        return MemoryUnitOfWork()
    engine: Engine = request.getfixturevalue("engine")
    upgrade(engine)

    def impatient(connection: Any, record: Any) -> None:
        connection.execute("PRAGMA busy_timeout=20")

    event.listen(engine, "connect", impatient)
    engine.dispose()
    return SqliteUnitOfWork(session_factory(engine))


def add_session(uow: UnitOfWork[LoginRepositories], token_hash: str, expires_at: datetime) -> None:
    with uow.write() as repos:
        repos.login_sessions.add(SessionRecord(token_hash, expires_at))


def test_there_is_no_admin_at_first(uow: UnitOfWork[LoginRepositories]) -> None:
    with uow.read() as repos:
        assert not repos.admins.exists()
        assert repos.admins.username() is None
        assert repos.admins.password_hash("rick") is None
        assert not repos.admins.has_password_hash("one")


def test_an_admin_is_found_by_name_and_password_hash(uow: UnitOfWork[LoginRepositories]) -> None:
    with uow.write() as repos:
        repos.admins.add("rick", "one")
        # A transaction sees what it has written.
        assert repos.admins.exists()

    with uow.read() as repos:
        assert repos.admins.username() == "rick"
        assert repos.admins.password_hash("rick") == "one"
        assert repos.admins.password_hash("someone") is None
        assert repos.admins.has_password_hash("one")


def test_the_password_hash_is_replaced(uow: UnitOfWork[LoginRepositories]) -> None:
    with uow.write() as repos:
        repos.admins.add("rick", "one")

    with uow.write() as repos:
        assert repos.admins.set_password_hash("two")

    with uow.read() as repos:
        assert repos.admins.password_hash("rick") == "two"
        assert not repos.admins.has_password_hash("one")


def test_there_is_no_password_to_replace_without_an_admin(
    uow: UnitOfWork[LoginRepositories],
) -> None:
    with uow.write() as repos:
        assert not repos.admins.set_password_hash("two")
        assert not repos.admins.exists()


def test_the_setup_code_is_stored_replaced_and_cleared(uow: UnitOfWork[LoginRepositories]) -> None:
    for code_hash in ("first", "second"):
        with uow.write() as repos:
            repos.setup_code.store(code_hash)
        with uow.read() as repos:
            assert repos.setup_code.stored_hash() == code_hash

    with uow.write() as repos:
        repos.setup_code.clear()
    with uow.read() as repos:
        assert repos.setup_code.stored_hash() is None


def test_a_login_session_is_found_until_it_is_deleted(uow: UnitOfWork[LoginRepositories]) -> None:
    with uow.write() as repos:
        repos.login_sessions.add(SessionRecord("a", NOW))
        assert repos.login_sessions.find("a") == SessionRecord("a", NOW)
    add_session(uow, "b", NOW)

    with uow.write() as repos:
        repos.login_sessions.delete("a")

    with uow.read() as repos:
        assert repos.login_sessions.find("a") is None
        assert repos.login_sessions.find("b") == SessionRecord("b", NOW)


def test_only_sessions_that_have_not_ended_are_live(uow: UnitOfWork[LoginRepositories]) -> None:
    add_session(uow, "ended", NOW)
    add_session(uow, "live", LATER)

    with uow.read() as repos:
        assert repos.login_sessions.live(NOW) == {"live"}


def test_sessions_that_have_ended_are_deleted(uow: UnitOfWork[LoginRepositories]) -> None:
    add_session(uow, "ended", NOW)
    add_session(uow, "live", LATER)

    with uow.write() as repos:
        repos.login_sessions.delete_expired(NOW)

    with uow.read() as repos:
        assert repos.login_sessions.find("ended") is None
        assert repos.login_sessions.find("live") is not None


def test_every_session_is_deleted(uow: UnitOfWork[LoginRepositories]) -> None:
    add_session(uow, "a", LATER)
    add_session(uow, "b", LATER)

    with uow.write() as repos:
        repos.login_sessions.delete_all()

    with uow.read() as repos:
        assert repos.login_sessions.live(NOW) == frozenset()


def test_only_a_live_session_is_renewed(uow: UnitOfWork[LoginRepositories]) -> None:
    add_session(uow, "ended", NOW)
    add_session(uow, "live", LATER)
    renewed_until = NOW + timedelta(days=30)

    with uow.write() as repos:
        assert not repos.login_sessions.renew("gone", renewed_until, NOW)
        assert not repos.login_sessions.renew("ended", renewed_until, NOW)
        assert repos.login_sessions.renew("live", renewed_until, NOW)

    with uow.read() as repos:
        assert repos.login_sessions.find("ended") == SessionRecord("ended", NOW)
        assert repos.login_sessions.find("live") == SessionRecord("live", renewed_until)
        assert repos.login_sessions.find("gone") is None


def test_a_write_that_raises_changes_nothing(uow: UnitOfWork[LoginRepositories]) -> None:
    add_session(uow, "a", LATER)

    with pytest.raises(KeyError), uow.write() as repos:
        repos.admins.add("rick", "one")
        repos.setup_code.store("code")
        repos.login_sessions.delete_all()
        raise KeyError

    with uow.read() as repos:
        assert not repos.admins.exists()
        assert repos.setup_code.stored_hash() is None
        assert repos.login_sessions.find("a") is not None


def test_a_read_keeps_nothing(uow: UnitOfWork[LoginRepositories]) -> None:
    with uow.read() as repos:
        repos.admins.add("rick", "one")
        repos.setup_code.store("code")

    with uow.read() as repos:
        assert not repos.admins.exists()
        assert repos.setup_code.stored_hash() is None


def test_a_write_inside_a_write_is_busy_and_leaves_the_outer_one_alone(
    uow: UnitOfWork[LoginRepositories],
) -> None:
    with uow.write() as repos:
        repos.admins.add("rick", "one")
        with pytest.raises(DatabaseBusy), uow.write() as inner:
            inner.setup_code.store("inner")
        repos.setup_code.store("outer")

    with uow.read() as repos:
        assert repos.admins.username() == "rick"
        assert repos.setup_code.stored_hash() == "outer"


def test_a_read_inside_a_write_sees_only_what_is_committed(
    uow: UnitOfWork[LoginRepositories],
) -> None:
    with uow.write() as repos:
        repos.admins.add("rick", "one")
        with uow.read() as inner:
            assert not inner.admins.exists()
        assert repos.admins.exists()


def test_a_write_inside_a_read_is_kept(uow: UnitOfWork[LoginRepositories]) -> None:
    with uow.read(), uow.write() as repos:
        repos.setup_code.store("code")

    with uow.read() as repos:
        assert repos.setup_code.stored_hash() == "code"


def test_a_read_is_not_a_snapshot(uow: UnitOfWork[LoginRepositories]) -> None:
    with uow.read() as repos:
        assert repos.setup_code.stored_hash() is None
        with uow.write() as writer:
            writer.setup_code.store("code")
        assert repos.setup_code.stored_hash() == "code"


@pytest.mark.parametrize("in_one_transaction", [True, False])
def test_a_second_admin_of_the_same_name_is_refused(
    uow: UnitOfWork[LoginRepositories], in_one_transaction: bool
) -> None:
    if not in_one_transaction:
        with uow.write() as repos:
            repos.admins.add("rick", "one")

    with pytest.raises(REFUSED), uow.write() as repos:
        if in_one_transaction:
            repos.admins.add("rick", "one")
        repos.admins.add("rick", "two")

    with uow.read() as repos:
        assert repos.admins.password_hash("rick") == (None if in_one_transaction else "one")


def test_a_second_session_with_the_same_token_is_refused(
    uow: UnitOfWork[LoginRepositories],
) -> None:
    add_session(uow, "a", NOW)

    with pytest.raises(REFUSED):
        add_session(uow, "a", LATER)

    with uow.read() as repos:
        assert repos.login_sessions.find("a") == SessionRecord("a", NOW)


def test_a_time_without_a_zone_is_refused(uow: UnitOfWork[LoginRepositories]) -> None:
    with pytest.raises(REFUSED):
        add_session(uow, "a", NOW.replace(tzinfo=None))

    with uow.read() as repos:
        assert repos.login_sessions.find("a") is None


def test_a_session_is_not_renewed_to_a_time_without_a_zone(
    uow: UnitOfWork[LoginRepositories],
) -> None:
    add_session(uow, "a", LATER)

    with pytest.raises(REFUSED), uow.write() as repos:
        repos.login_sessions.renew("a", LATER.replace(tzinfo=None), NOW)

    with uow.read() as repos:
        assert repos.login_sessions.find("a") == SessionRecord("a", LATER)
