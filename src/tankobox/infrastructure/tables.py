"""The database schema. Migrations in ``migrations/`` must match it."""

from collections.abc import Mapping
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any, ClassVar

from sqlalchemy import (
    JSON,
    BigInteger,
    DateTime,
    Dialect,
    Enum,
    ForeignKey,
    Index,
    Integer,
    MetaData,
    Text,
    TypeDecorator,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from tankobox.domain.comic import (
    ComicFormat,
    FileStatus,
    LibraryStatus,
    LibraryType,
    Source,
)

# FTS5 virtual tables, created by migrations. They and their shadow tables have no model, and
# both names start with this.
SEARCH_TABLE = "comic_search"


def include_name(name: str | None, type_: str, parent_names: Mapping[str, str | None]) -> bool:
    """Alembic filter that leaves the search tables out of schema comparisons."""
    return not (type_ == "table" and name is not None and name.startswith(SEARCH_TABLE))


class UTCDateTime(TypeDecorator[datetime]):
    """SQLite keeps no time zone, so times are stored as UTC and read back as UTC."""

    impl = DateTime
    cache_ok = True

    def process_bind_param(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        if value is None:
            return None
        if value.utcoffset() is None:
            raise ValueError("a time zone is required")
        return value.astimezone(UTC).replace(tzinfo=None)

    def process_result_value(self, value: datetime | None, dialect: Dialect) -> datetime | None:
        return None if value is None else value.replace(tzinfo=UTC)


class SourceType(TypeDecorator[Source]):
    """Stores a ``Source`` as its rank, so SQL can compare ranks too."""

    impl = Integer
    cache_ok = True

    def process_bind_param(self, value: Source | None, dialect: Dialect) -> int | None:
        return None if value is None else int(value)

    def process_result_value(self, value: int | None, dialect: Dialect) -> Source | None:
        return None if value is None else Source(value)


def _enum(enum: type[StrEnum]) -> Enum:
    """Stores an enum's value as text, with no database constraint to migrate later."""
    return Enum(
        enum,
        native_enum=False,
        length=16,
        values_callable=lambda members: [member.value for member in members],
    )


def _now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    # Named constraints let later SQLite batch migrations refer to them.
    metadata = MetaData(
        naming_convention={
            "ix": "ix_%(table_name)s_%(column_0_name)s",
            "uq": "uq_%(table_name)s_%(column_0_N_name)s",
            "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
            "pk": "pk_%(table_name)s",
        }
    )
    type_annotation_map: ClassVar[dict[Any, Any]] = {
        LibraryType: _enum(LibraryType),
        LibraryStatus: _enum(LibraryStatus),
        FileStatus: _enum(FileStatus),
        ComicFormat: _enum(ComicFormat),
        Source: SourceType,
        datetime: UTCDateTime,
    }


class Library(Base):
    __tablename__ = "library"
    # An id is never given out twice: scans, jobs and browsers hold on to them.
    __table_args__ = {"sqlite_autoincrement": True}  # noqa: RUF012

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    type: Mapped[LibraryType]
    location: Mapped[str] = mapped_column(default="local")
    # Set for cloud libraries, which arrive with the cloud connection table.
    connection_id: Mapped[int | None]
    root_path: Mapped[str]
    status: Mapped[LibraryStatus] = mapped_column(default=LibraryStatus.ONLINE)
    # What the last write test found, and why not if it failed.
    writable: Mapped[bool] = mapped_column(default=False)
    writable_reason: Mapped[str | None]
    # Comics a scan found gone and is waiting for the user to confirm: how many, which, and
    # those the user has confirmed for the next scan.
    pending_missing: Mapped[int] = mapped_column(default=0)
    waiting_ids: Mapped[list[int]] = mapped_column(JSON, default=list)
    approved_ids: Mapped[list[int]] = mapped_column(JSON, default=list)
    # The size and modified time of each file the last finished scan could not read, by path.
    unread_files: Mapped[dict[str, list[int]]] = mapped_column(JSON, default=dict)
    # The folder has just moved: the scan after it keeps records apart and asks about
    # everything gone, until a finished scan settles it.
    just_moved: Mapped[bool] = mapped_column(default=False)


class LibraryCheck(Base):
    __tablename__ = "library_check"
    # An id is never given out twice: the switch names the check it is based on.
    __table_args__ = {"sqlite_autoincrement": True}  # noqa: RUF012

    id: Mapped[int] = mapped_column(primary_key=True)
    library_id: Mapped[int] = mapped_column(
        ForeignKey("library.id", ondelete="CASCADE"), unique=True
    )
    root_path: Mapped[str]
    # Comics that are not missing, those the quick check could not find, and files that
    # are no known comic.
    total: Mapped[int]
    missing_ids: Mapped[list[int]] = mapped_column(JSON)
    new_files: Mapped[int]
    # A stamp of the comics on record, so the switch can refuse a stale check.
    digest: Mapped[str]
    # Whether the deeper check has recorded its numbers, and the job doing it if not yet.
    looked: Mapped[bool] = mapped_column(default=False)
    job_id: Mapped[int | None]


class Comic(Base):
    __tablename__ = "comic"
    __table_args__ = (
        UniqueConstraint("library_id", "relative_path"),
        {"sqlite_autoincrement": True},
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    library_id: Mapped[int] = mapped_column(ForeignKey("library.id", ondelete="CASCADE"))
    # NFC form, for comparing. ``disk_path`` is the exact name on disk, for opening.
    relative_path: Mapped[str]
    disk_path: Mapped[str]
    format: Mapped[ComicFormat]
    size: Mapped[int] = mapped_column(BigInteger)
    mtime_ns: Mapped[int] = mapped_column(BigInteger)
    # Both stay empty until the file has been read.
    page_count: Mapped[int | None]
    fingerprint: Mapped[str | None] = mapped_column(index=True)
    file_status: Mapped[FileStatus] = mapped_column(default=FileStatus.PRESENT)
    status_reason: Mapped[str | None]
    added_at: Mapped[datetime] = mapped_column(default=_now)
    series_sort: Mapped[str | None]
    volume_sort: Mapped[float | None]
    number_sort: Mapped[float | None]
    title_sort: Mapped[str] = mapped_column(default="", server_default="")
    # The library type the values from the file's name were worked out for. Empty also asks a
    # scan to read the name again, as a migration does after the rules for names change.
    filename_type: Mapped[LibraryType | None]


class ComicField(Base):
    __tablename__ = "comic_field"

    comic_id: Mapped[int] = mapped_column(
        ForeignKey("comic.id", ondelete="CASCADE"), primary_key=True
    )
    name: Mapped[str] = mapped_column(primary_key=True)
    value: Mapped[str] = mapped_column(Text)
    source: Mapped[Source]
    locked: Mapped[bool] = mapped_column(default=False)


class ReadingProgress(Base):
    __tablename__ = "reading_progress"

    comic_id: Mapped[int] = mapped_column(
        ForeignKey("comic.id", ondelete="CASCADE"), primary_key=True
    )
    last_page: Mapped[int] = mapped_column(default=0)
    finished: Mapped[bool] = mapped_column(default=False)
    last_read_at: Mapped[datetime]
    status_changed_at: Mapped[datetime | None]
    # Which reader last reported, and its count of reports, so that a late one can be told.
    reader: Mapped[str | None]
    sequence: Mapped[int | None] = mapped_column(BigInteger)
    # Finished before and being read once more, so that even its first page is in progress.
    again: Mapped[bool] = mapped_column(default=False, server_default=text("0"))


class ComicRead(Base):
    """One time a comic was finished."""

    __tablename__ = "comic_read"
    # A reading is counted once. A mark has none, and SQLite lets many rows have none.
    __table_args__ = (UniqueConstraint("comic_id", "reading"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    comic_id: Mapped[int] = mapped_column(ForeignKey("comic.id", ondelete="CASCADE"))
    read_at: Mapped[datetime]
    reading: Mapped[str | None]


class Job(Base):
    __tablename__ = "job"
    # For claiming the next job of a lane.
    __table_args__ = (Index("ix_job_lane_state", "lane", "state"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str]
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    lane: Mapped[str]
    state: Mapped[str] = mapped_column(default="queued")
    dedupe_key: Mapped[str | None] = mapped_column(index=True)
    worker_id: Mapped[str | None]
    heartbeat_at: Mapped[datetime | None]
    attempts: Mapped[int] = mapped_column(default=0)
    done: Mapped[int] = mapped_column(default=0)
    total: Mapped[int] = mapped_column(default=0)
    message: Mapped[str] = mapped_column(default="")
    created_at: Mapped[datetime] = mapped_column(default=_now)


class JobItem(Base):
    """One thing a job could not do, and why."""

    __tablename__ = "job_item"

    id: Mapped[int] = mapped_column(primary_key=True)
    job_id: Mapped[int] = mapped_column(ForeignKey("job.id", ondelete="CASCADE"), index=True)
    item: Mapped[str]
    reason: Mapped[str]


class Admin(Base):
    __tablename__ = "admin"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str]


class LoginSession(Base):
    """A signed-in browser. Only a hash of its token is kept."""

    __tablename__ = "session"

    token_hash: Mapped[str] = mapped_column(primary_key=True)
    expires_at: Mapped[datetime]


class Setting(Base):
    __tablename__ = "setting"

    key: Mapped[str] = mapped_column(primary_key=True)
    value: Mapped[str] = mapped_column(Text)
