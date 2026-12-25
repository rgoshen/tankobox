"""The application's ports kept in memory, for fast tests of its rules.

mypy checks this file along with ``src``, so it can't drift from the ports unnoticed.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, field
from datetime import datetime

from tankobox.application.ports.login import LoginRepositories, SessionRecord
from tankobox.application.ports.unit_of_work import DatabaseBusy, UnitOfWork


@dataclass
class _Data:
    # Each admin's password hash, by username.
    admins: dict[str, str] = field(default_factory=dict)
    sessions: dict[str, SessionRecord] = field(default_factory=dict)
    code_hash: str | None = None


class _Transaction:
    """What one block sees: what has been committed, until it writes something of its own."""

    def __init__(self, uow: MemoryUnitOfWork) -> None:
        self._uow = uow
        self.own: _Data | None = None
        self.ended = False

    def _check(self) -> None:
        if self.ended:
            raise RuntimeError("this transaction has ended")

    def look(self) -> _Data:
        self._check()
        return self._uow.committed if self.own is None else self.own

    def change(self) -> _Data:
        self._check()
        if self.own is None:
            self._uow.lock(self)
            self.own = deepcopy(self._uow.committed)
        return self.own


class _Admins:
    def __init__(self, transaction: _Transaction) -> None:
        self._transaction = transaction

    def exists(self) -> bool:
        return bool(self._transaction.look().admins)

    def username(self) -> str | None:
        return next(iter(self._transaction.look().admins), None)

    def password_hash(self, username: str) -> str | None:
        return self._transaction.look().admins.get(username)

    def has_password_hash(self, password_hash: str) -> bool:
        return password_hash in self._transaction.look().admins.values()

    def add(self, username: str, password_hash: str) -> None:
        admins = self._transaction.change().admins
        if username in admins:
            raise ValueError("there is already an admin of that name")
        admins[username] = password_hash

    def set_password_hash(self, password_hash: str) -> bool:
        username = self.username()
        if username is None:
            return False
        self._transaction.change().admins[username] = password_hash
        return True


class _LoginSessions:
    def __init__(self, transaction: _Transaction) -> None:
        self._transaction = transaction

    def find(self, token_hash: str) -> SessionRecord | None:
        return self._transaction.look().sessions.get(token_hash)

    def add(self, session: SessionRecord) -> None:
        if session.expires_at.utcoffset() is None:
            raise ValueError("a time zone is required")
        sessions = self._transaction.change().sessions
        if session.token_hash in sessions:
            raise ValueError("there is already a session with that token")
        sessions[session.token_hash] = session

    def renew(self, token_hash: str, expires_at: datetime, now: datetime) -> bool:
        if expires_at.utcoffset() is None:
            raise ValueError("a time zone is required")
        session = self.find(token_hash)
        if session is None or session.expires_at <= now:
            return False
        self._transaction.change().sessions[token_hash] = SessionRecord(token_hash, expires_at)
        return True

    def live(self, now: datetime) -> frozenset[str]:
        sessions = self._transaction.look().sessions
        return frozenset(token for token, session in sessions.items() if session.expires_at > now)

    def delete(self, token_hash: str) -> None:
        self._transaction.change().sessions.pop(token_hash, None)

    def delete_expired(self, now: datetime) -> None:
        sessions = self._transaction.change().sessions
        for token in sessions.keys() - self.live(now):
            del sessions[token]

    def delete_all(self) -> None:
        self._transaction.change().sessions.clear()


class _SetupCode:
    def __init__(self, transaction: _Transaction) -> None:
        self._transaction = transaction

    def stored_hash(self) -> str | None:
        return self._transaction.look().code_hash

    def store(self, code_hash: str) -> None:
        self._transaction.change().code_hash = code_hash

    def clear(self) -> None:
        self._transaction.change().code_hash = None


class _Repositories:
    def __init__(self, transaction: _Transaction) -> None:
        self.admins = _Admins(transaction)
        self.login_sessions = _LoginSessions(transaction)
        self.setup_code = _SetupCode(transaction)


class MemoryUnitOfWork:
    """Locks, commits and discards as SQLite does, except that a busy database never waits."""

    def __init__(self) -> None:
        self.committed = _Data()
        self._open: list[_Transaction] = []
        self._writer: _Transaction | None = None

    @property
    def active(self) -> bool:
        """Whether a transaction is running."""
        return bool(self._open)

    @property
    def writing(self) -> bool:
        """Whether one of them holds the write lock."""
        return self._writer is not None

    def lock(self, transaction: _Transaction) -> None:
        if self._writer is not None:
            raise DatabaseBusy
        self._writer = transaction

    @contextmanager
    def _transaction(self) -> Iterator[_Transaction]:
        transaction = _Transaction(self)
        self._open.append(transaction)
        try:
            yield transaction
        finally:
            transaction.ended = True
            self._open.remove(transaction)
            if self._writer is transaction:
                self._writer = None

    @contextmanager
    def read(self) -> Iterator[_Repositories]:
        with self._transaction() as transaction:
            yield _Repositories(transaction)

    @contextmanager
    def write(self) -> Iterator[_Repositories]:
        with self._transaction() as transaction:
            data = transaction.change()
            yield _Repositories(transaction)
            self.committed = data


def _checked_against_the_port(uow: MemoryUnitOfWork) -> UnitOfWork[LoginRepositories]:
    return uow
