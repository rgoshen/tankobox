"""The admin, login sessions and setup code in SQLite."""

from datetime import datetime

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from tankobox.application.ports.login import SessionRecord
from tankobox.infrastructure.tables import Admin, LoginSession, Setting

_CODE_KEY = "setup_code_hash"


class SqliteAdmins:
    def __init__(self, session: Session) -> None:
        self._session = session

    def exists(self) -> bool:
        return self._session.scalar(select(Admin.id).limit(1)) is not None

    def username(self) -> str | None:
        return self._session.scalar(select(Admin.username).limit(1))

    def password_hash(self, username: str) -> str | None:
        query = select(Admin.password_hash).where(Admin.username == username)
        return self._session.scalar(query)

    def has_password_hash(self, password_hash: str) -> bool:
        query = select(Admin.id).where(Admin.password_hash == password_hash)
        return self._session.scalar(query) is not None

    def add(self, username: str, password_hash: str) -> None:
        self._session.add(Admin(username=username, password_hash=password_hash))

    def set_password_hash(self, password_hash: str) -> bool:
        admin = self._session.scalar(select(Admin).limit(1))
        if admin is None:
            return False
        admin.password_hash = password_hash
        return True


class SqliteLoginSessions:
    def __init__(self, session: Session) -> None:
        self._session = session

    def find(self, token_hash: str) -> SessionRecord | None:
        row = self._session.get(LoginSession, token_hash)
        return None if row is None else SessionRecord(row.token_hash, row.expires_at)

    def add(self, session: SessionRecord) -> None:
        self._session.add(
            LoginSession(token_hash=session.token_hash, expires_at=session.expires_at)
        )

    def renew(self, token_hash: str, expires_at: datetime, now: datetime) -> bool:
        renewed = self._session.scalar(
            update(LoginSession)
            .where(LoginSession.token_hash == token_hash, LoginSession.expires_at > now)
            .values(expires_at=expires_at)
            .returning(LoginSession.token_hash)
        )
        return renewed is not None

    def live(self, now: datetime) -> frozenset[str]:
        query = select(LoginSession.token_hash).where(LoginSession.expires_at > now)
        return frozenset(self._session.scalars(query))

    def delete(self, token_hash: str) -> None:
        self._session.execute(delete(LoginSession).where(LoginSession.token_hash == token_hash))

    def delete_expired(self, now: datetime) -> None:
        self._session.execute(delete(LoginSession).where(LoginSession.expires_at <= now))

    def delete_all(self) -> None:
        self._session.execute(delete(LoginSession))


class SqliteSetupCode:
    def __init__(self, session: Session) -> None:
        self._session = session

    def stored_hash(self) -> str | None:
        return self._session.scalar(select(Setting.value).where(Setting.key == _CODE_KEY))

    def store(self, code_hash: str) -> None:
        self._session.merge(Setting(key=_CODE_KEY, value=code_hash))

    def clear(self) -> None:
        self._session.execute(delete(Setting).where(Setting.key == _CODE_KEY))
