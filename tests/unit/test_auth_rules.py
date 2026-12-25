"""The login rules, on their own: no database."""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta

import argon2
import pytest

from memory_uow import MemoryUnitOfWork
from tankobox.application.auth import (
    SESSION_LIFETIME,
    AuthService,
    NoAdminError,
    SetupDoneError,
    SignedIn,
    WrongCodeError,
)
from tankobox.application.ports.login import LoginRepositories
from tankobox.application.ports.unit_of_work import DatabaseBusy, DatabaseUnavailable

PASSWORD = "correct horse battery"


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 1, 1, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now


class FailingWrites(MemoryUnitOfWork):
    # Raised instead of starting a write.
    failure: type[DatabaseUnavailable] | None = None

    @contextmanager
    def write(self) -> Iterator[LoginRepositories]:
        if self.failure is not None:
            raise self.failure
        with super().write() as repositories:
            yield repositories


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def uow() -> FailingWrites:
    return FailingWrites()


@pytest.fixture
def auth(uow: FailingWrites, clock: Clock) -> AuthService:
    return AuthService(uow, clock)


def set_up(auth: AuthService) -> str:
    code = auth.issue_setup_code()
    assert code
    return auth.create_admin(code, "rick", PASSWORD)


def test_setup_takes_the_latest_code_once(auth: AuthService) -> None:
    first = auth.issue_setup_code()
    second = auth.issue_setup_code()
    assert first and second and first != second
    assert not auth.check_setup_code(first)
    with pytest.raises(WrongCodeError):
        auth.create_admin(first, "rick", PASSWORD)
    assert auth.needs_setup()

    token = auth.create_admin(f" {second.lower()} ", "rick", PASSWORD)

    assert auth.authenticate(token) == SignedIn("rick", False)
    assert auth.admin_name() == "rick"
    assert not auth.needs_setup()
    assert not auth.check_setup_code(second)
    assert auth.issue_setup_code() is None
    with pytest.raises(SetupDoneError):
        auth.create_admin(second, "someone", PASSWORD)


@pytest.mark.parametrize("username, password", [("rick", "wrong"), ("someone", PASSWORD)])
def test_a_wrong_name_or_password_gives_no_session(
    auth: AuthService, username: str, password: str
) -> None:
    set_up(auth)
    before = auth.live_sessions()

    assert auth.log_in(username, password) is None
    assert auth.live_sessions() == before


def test_passwords_are_hashed_outside_a_transaction_even_for_an_unknown_name(
    auth: AuthService, uow: FailingWrites, monkeypatch: pytest.MonkeyPatch
) -> None:
    worked: list[bool] = []
    real_hash = argon2.PasswordHasher.hash
    real_verify = argon2.PasswordHasher.verify

    def hashing(self: argon2.PasswordHasher, password: str) -> str:
        worked.append(uow.active)
        return real_hash(self, password)

    def verifying(self: argon2.PasswordHasher, stored: str, password: str) -> bool:
        worked.append(uow.active)
        return real_verify(self, stored, password)

    monkeypatch.setattr(argon2.PasswordHasher, "hash", hashing)
    monkeypatch.setattr(argon2.PasswordHasher, "verify", verifying)

    set_up(auth)
    assert auth.log_in("someone", PASSWORD) is None
    assert auth.log_in("rick", PASSWORD)
    auth.reset_password("a new password")

    # One each: the new admin's hash, the unknown name, the known one and the reset.
    assert worked == [False] * 4


def test_a_reset_while_the_password_is_checked_gives_no_session(
    auth: AuthService, monkeypatch: pytest.MonkeyPatch
) -> None:
    set_up(auth)
    real_verify = argon2.PasswordHasher.verify

    def reset_meanwhile(self: argon2.PasswordHasher, stored: str, password: str) -> bool:
        auth.reset_password("a new password")
        return real_verify(self, stored, password)

    monkeypatch.setattr(argon2.PasswordHasher, "verify", reset_meanwhile)

    assert auth.log_in("rick", PASSWORD) is None
    assert auth.live_sessions() == frozenset()


def test_a_reset_changes_the_password_and_ends_every_session(auth: AuthService) -> None:
    token = set_up(auth)

    auth.reset_password("a new password")

    assert auth.authenticate(token) is None
    assert auth.log_in("rick", PASSWORD) is None
    assert auth.log_in("rick", "a new password")


def test_there_is_no_password_to_reset_before_setup(auth: AuthService) -> None:
    with pytest.raises(NoAdminError):
        auth.reset_password(PASSWORD)


def test_a_session_is_renewed_at_most_once_a_day(auth: AuthService, clock: Clock) -> None:
    token = set_up(auth)
    clock.now += timedelta(days=1)
    assert auth.authenticate(token) == SignedIn("rick", False)

    clock.now += timedelta(seconds=1)
    assert auth.authenticate(token) == SignedIn("rick", True)
    assert auth.authenticate(token) == SignedIn("rick", False)

    clock.now += SESSION_LIFETIME
    assert auth.authenticate(token) is None


@pytest.mark.parametrize("failure", [DatabaseBusy, DatabaseUnavailable])
def test_a_database_that_cannot_write_puts_renewal_off(
    auth: AuthService,
    uow: FailingWrites,
    clock: Clock,
    caplog: pytest.LogCaptureFixture,
    failure: type[DatabaseUnavailable],
) -> None:
    token = set_up(auth)
    clock.now += timedelta(days=2)
    uow.failure = failure

    assert auth.authenticate(token) == SignedIn("rick", False)

    assert "could not be renewed" in caplog.text
    uow.failure = None
    assert auth.authenticate(token) == SignedIn("rick", True)


def test_logging_out_ends_only_that_session(auth: AuthService) -> None:
    first = set_up(auth)
    second = auth.log_in("rick", PASSWORD)
    assert second

    auth.log_out(first)

    assert auth.authenticate(first) is None
    assert auth.authenticate(second)
    assert auth.live_sessions() == {auth.token_hash(second)}


@pytest.mark.parametrize("tidy", ["purge", "log in"])
def test_ended_sessions_are_removed(
    auth: AuthService, uow: FailingWrites, clock: Clock, tidy: str
) -> None:
    token = set_up(auth)
    clock.now += SESSION_LIFETIME

    if tidy == "purge":
        auth.purge_expired()
    else:
        assert auth.log_in("rick", PASSWORD)

    with uow.read() as repos:
        assert repos.login_sessions.find(auth.token_hash(token)) is None
