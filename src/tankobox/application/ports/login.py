"""What signing in keeps: the admin, the login sessions and the setup code."""

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


@dataclass(frozen=True)
class SessionRecord:
    """A signed-in browser. Only a hash of its token is kept."""

    token_hash: str
    expires_at: datetime


class AdminRepository(Protocol):
    def exists(self) -> bool: ...

    def username(self) -> str | None: ...

    def password_hash(self, username: str) -> str | None:
        """None if there is no admin of that name."""

    def has_password_hash(self, password_hash: str) -> bool:
        """Whether the admin's password is still the one with this hash."""

    def add(self, username: str, password_hash: str) -> None: ...

    def set_password_hash(self, password_hash: str) -> bool:
        """False if there is no admin."""


class LoginSessionRepository(Protocol):
    def find(self, token_hash: str) -> SessionRecord | None: ...

    def add(self, session: SessionRecord) -> None: ...

    def renew(self, token_hash: str, expires_at: datetime, now: datetime) -> bool:
        """Moves the end of a session that is still live at ``now``. False if there is none."""

    def live(self, now: datetime) -> frozenset[str]:
        """The token hash of every session that has not ended."""

    def delete(self, token_hash: str) -> None: ...

    def delete_expired(self, now: datetime) -> None: ...

    def delete_all(self) -> None: ...


class SetupCodeRepository(Protocol):
    def stored_hash(self) -> str | None: ...

    def store(self, code_hash: str) -> None:
        """Replaces any earlier one."""

    def clear(self) -> None: ...


class LoginRepositories(Protocol):
    """What signing in needs of one transaction."""

    @property
    def admins(self) -> AdminRepository: ...

    @property
    def login_sessions(self) -> LoginSessionRepository: ...

    @property
    def setup_code(self) -> SetupCodeRepository: ...
