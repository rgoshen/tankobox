"""The admin account: first-run setup, passwords, sessions and the limit on guessing.

Only hashes of the setup code, the password and session tokens are kept.
Argon2 is slow on purpose, so these methods must not run on an event loop.
"""

import hashlib
import hmac
import logging
import secrets
import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from tankobox.application.ports.login import LoginRepositories, SessionRecord
from tankobox.application.ports.unit_of_work import DatabaseUnavailable, UnitOfWork

log = logging.getLogger(__name__)

PASSWORD_MIN_LENGTH = 12
# Bounds what one request can make Argon2 work on.
PASSWORD_MAX_LENGTH = 1024
USERNAME_MAX_LENGTH = 64

SESSION_LIFETIME = timedelta(days=30)
_RENEW_AFTER = timedelta(days=1)

# No I, L, O, 0 or 1, which are easy to mistake for each other.
_CODE_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
_CODE_LENGTH = 8


class SetupDoneError(Exception):
    """There is already an admin."""


class WrongCodeError(Exception):
    """The setup code is not the one from the latest start."""


class NoAdminError(Exception):
    """Setup hasn't been done yet."""


@dataclass(frozen=True)
class SignedIn:
    username: str
    # The session was extended, so the browser's cookie should be too.
    renewed: bool


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", "backslashreplace")).hexdigest()


def _code_matches(repos: LoginRepositories, code: str) -> bool:
    stored = repos.setup_code.stored_hash()
    return stored is not None and hmac.compare_digest(stored, _digest(code.strip().upper()))


class AuthService:
    def __init__(
        self, uow: UnitOfWork[LoginRepositories], clock: Callable[[], datetime] = _utcnow
    ) -> None:
        self._uow = uow
        self._clock = clock
        self._hasher = PasswordHasher()
        # Checked when the username is unknown, so that takes as long as a wrong password.
        self._decoy_hash = self._hasher.hash(secrets.token_urlsafe())

    def needs_setup(self) -> bool:
        with self._uow.read() as repos:
            return not repos.admins.exists()

    def admin_name(self) -> str | None:
        with self._uow.read() as repos:
            return repos.admins.username()

    def issue_setup_code(self) -> str | None:
        """Makes a new code, replacing any earlier one. None once there is an admin."""
        code = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(_CODE_LENGTH))
        with self._uow.write() as repos:
            if repos.admins.exists():
                return None
            repos.setup_code.store(_digest(code))
        return code

    def check_setup_code(self, code: str) -> bool:
        with self._uow.read() as repos:
            return _code_matches(repos, code)

    def create_admin(self, code: str, username: str, password: str) -> str:
        """Creates the one admin account and returns a session token for it."""
        password_hash = self._hasher.hash(password)
        with self._uow.write() as repos:
            # Checked again here, where no other request can change the answer.
            if repos.admins.exists():
                raise SetupDoneError
            if not _code_matches(repos, code):
                raise WrongCodeError
            repos.admins.add(username, password_hash)
            repos.setup_code.clear()
            return self._new_session(repos)

    def log_in(self, username: str, password: str) -> str | None:
        """A new session token, or None if the username or password is wrong."""
        with self._uow.read() as repos:
            stored = repos.admins.password_hash(username)
        try:
            self._hasher.verify(stored or self._decoy_hash, password)
        except VerifyMismatchError:
            return None
        if stored is None:
            return None
        with self._uow.write() as repos:
            # A reset while the password was being checked must still shut this out.
            if not repos.admins.has_password_hash(stored):
                return None
            return self._new_session(repos)

    def _new_session(self, repos: LoginRepositories) -> str:
        repos.login_sessions.delete_expired(self._clock())
        token = secrets.token_urlsafe(32)
        repos.login_sessions.add(SessionRecord(_digest(token), self._clock() + SESSION_LIFETIME))
        return token

    def purge_expired(self) -> None:
        with self._uow.write() as repos:
            repos.login_sessions.delete_expired(self._clock())

    def authenticate(self, token: str) -> SignedIn | None:
        """Who the token belongs to. Using a session extends it, at most once a day."""
        now = self._clock()
        with self._uow.read() as repos:
            session = repos.login_sessions.find(_digest(token))
            username = repos.admins.username()
        if session is None or username is None or session.expires_at <= now:
            return None
        if session.expires_at - now >= SESSION_LIFETIME - _RENEW_AFTER:
            return SignedIn(username, False)
        try:
            if not self._renew(token):
                return None
        except DatabaseUnavailable:
            # The session is still good, and a later request can extend it.
            log.warning("a session could not be renewed", exc_info=True)
            return SignedIn(username, False)
        return SignedIn(username, True)

    def _renew(self, token: str) -> bool:
        """False if the session has gone since it was read."""
        now = self._clock()
        with self._uow.write() as repos:
            return repos.login_sessions.renew(_digest(token), now + SESSION_LIFETIME, now)

    @staticmethod
    def token_hash(token: str) -> str:
        """What a session is kept under, to look for among ``live_sessions``."""
        return _digest(token)

    def live_sessions(self) -> frozenset[str]:
        """The hash of every session that has not ended."""
        with self._uow.read() as repos:
            return repos.login_sessions.live(self._clock())

    def log_out(self, token: str) -> None:
        with self._uow.write() as repos:
            repos.login_sessions.delete(_digest(token))

    def reset_password(self, password: str) -> None:
        """Changes the admin's password and ends every session."""
        password_hash = self._hasher.hash(password)
        with self._uow.write() as repos:
            if not repos.admins.set_password_hash(password_hash):
                raise NoAdminError
            repos.login_sessions.delete_all()


class RateLimiter:
    """Allows ``limit`` failures per key in ``window`` seconds, then blocks it for as long.

    Kept in memory, which is enough for one web process. An attempt is counted when it starts,
    so that attempts made at the same time can't all get through, and refunded if it succeeds.
    """

    def __init__(
        self,
        limit: int = 5,
        window: float = 900.0,
        max_keys: int = 10_000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._limit = limit
        self._window = window
        self._max_keys = max_keys
        self._clock = clock
        # Least recently tried first.
        self._failures: OrderedDict[str, list[float]] = OrderedDict()
        # The last failure of each block that has been reported.
        self._reported: dict[str, float] = {}
        self._lock = threading.Lock()

    def __len__(self) -> int:
        return len(self._failures)

    def acquire(self, key: str) -> float | None:
        """Counts an attempt, or returns how many seconds the key is still blocked."""
        with self._lock:
            now = self._clock()
            times = self._failures.get(key, [])
            if len(times) >= self._limit:
                # The block runs from the last failure that was allowed.
                if (remaining := times[-1] + self._window - now) > 0:
                    return remaining
                times = []
            times = [then for then in times if now - then < self._window]
            if key not in self._failures and len(self._failures) >= self._max_keys:
                self._evict()
            self._failures[key] = [*times, now]
            self._failures.move_to_end(key)
            return None

    def newly_blocked(self, key: str) -> bool:
        """True the first time it is asked about each block, for the log."""
        with self._lock:
            times = self._failures.get(key, [])
            if len(times) < self._limit or self._reported.get(key) == times[-1]:
                return False
            self._reported[key] = times[-1]
            return True

    def refund(self, key: str) -> None:
        with self._lock:
            times = self._failures.get(key)
            if times:
                times.pop()
                if not times:
                    self._forget(key)

    def _evict(self) -> None:
        """Forgets the least recently tried key, sparing blocked ones while it can."""
        unblocked = (key for key, times in self._failures.items() if len(times) < self._limit)
        self._forget(next(unblocked, next(iter(self._failures))))

    def _forget(self, key: str) -> None:
        del self._failures[key]
        self._reported.pop(key, None)
