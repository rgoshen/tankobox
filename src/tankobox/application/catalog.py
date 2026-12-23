"""Browsing and searching comics, reading progress, and removing missing ones.

The search tables are kept by ``reindex``, in the transaction that changes a comic, and by a
trigger that removes a comic's rows with it.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import ColumnElement, Select, func, select
from sqlalchemy.orm import Session, sessionmaker

from tankobox.application.ports.catalog import SearchRepositories
from tankobox.domain.browsing import (
    Filters,
    Order,
    Progress,
    ProgressRecord,
    Sort,
    Status,
    next_progress,
    shown_progress,
    sort_order,
)
from tankobox.domain.comic import ComicFormat, FileStatus, Source
from tankobox.domain.search import (
    SEARCHED_FIELDS,
    Document,
    ReadingDirection,
    file_name,
    fold,
    reading_direction,
    real_path,
    search_document,
)
from tankobox.infrastructure.db import write_transaction
from tankobox.infrastructure.search_index import search_conditions, stored_fields
from tankobox.infrastructure.tables import Comic, ComicField, Library, ReadingProgress


class Documents:
    """What is to be indexed for comics, kept by what it is made from.

    Folding is the slow part of indexing, so this lets it be done before a write lock is taken.
    """

    def __init__(self) -> None:
        self._made: dict[tuple[str | None, ...], Document] = {}

    def of(self, fields: Mapping[str, str], relative_path: str) -> Document:
        key = (file_name(relative_path), *(fields.get(name) for name in SEARCHED_FIELDS))
        if (made := self._made.get(key)) is None:
            made = self._made[key] = search_document(fields, relative_path)
        return made


def reindex(repos: SearchRepositories, comic_id: int) -> None:
    """Brings the search tables up to date with a comic.

    ``repos`` must be of the write transaction that changed it.
    """
    if (source := repos.search_index.source(comic_id)) is None:
        return
    path, fields = source
    repos.search_index.write({comic_id: search_document(fields, path)})


class CatalogError(Exception):
    """A request about a comic that can't be done. ``code`` is for the web app to translate."""

    status = 500
    code = "failed"
    detail = "Something went wrong. The log has the details."

    def __init__(self) -> None:
        super().__init__(self.detail)


class NoSuchComicError(CatalogError):
    status, code, detail = 404, "comic_not_found", "There is no such comic."


class ComicNotMissingError(CatalogError):
    status, code = 409, "comic_not_missing"
    detail = "Only a comic whose file is missing can be removed."


@dataclass(frozen=True)
class Item:
    id: int
    library_id: int
    title: str | None
    series: str | None
    volume: str | None
    number: str | None
    file_name: str
    page_count: int | None
    file_status: FileStatus
    fingerprint: str | None
    reading_direction: ReadingDirection
    progress: Progress | None


@dataclass(frozen=True)
class SeriesGroup:
    series: str | None
    count: int
    # Comics not finished.
    unread: int
    cover_comic_id: int | None
    cover_fingerprint: str | None


@dataclass(frozen=True)
class Field:
    value: str
    source: str
    locked: bool


@dataclass(frozen=True)
class Detail:
    id: int
    library_id: int
    relative_path: str
    format: ComicFormat
    size: int
    modified_at: datetime | None
    added_at: datetime
    page_count: int | None
    fingerprint: str | None
    file_status: FileStatus
    status_reason: str | None
    reading_direction: ReadingDirection
    progress: Progress | None
    fields: dict[str, Field]


def _record(row: ReadingProgress) -> ProgressRecord:
    return ProgressRecord(row.last_page, row.finished, row.last_read_at, row.reader, row.sequence)


def _progress(row: ReadingProgress, page_count: int | None) -> Progress:
    return shown_progress(_record(row), page_count)


def _finished() -> ColumnElement[bool]:
    return func.coalesce(ReadingProgress.finished, False).is_(True)


def _status_condition(status: Status) -> ColumnElement[bool]:
    started = func.coalesce(ReadingProgress.last_page, 0) > 0
    match status:
        case Status.READ:
            return _finished()
        case Status.IN_PROGRESS:
            return ~_finished() & started
        case Status.UNREAD:
            return ~_finished() & ~started
        case Status.MISSING:
            return Comic.file_status == FileStatus.MISSING
        case Status.UNREADABLE:
            return Comic.file_status == FileStatus.UNREADABLE


def _conditions(filters: Filters) -> list[ColumnElement[bool]]:
    conditions: list[ColumnElement[bool]] = []
    if filters.library is not None:
        conditions.append(Comic.library_id == filters.library)
    if filters.series == "":
        conditions.append(Comic.series_sort.is_(None))
    elif filters.series is not None:
        conditions.append(Comic.series_sort == fold(filters.series))
    if filters.status is not None:
        conditions.append(_status_condition(filters.status))
    if filters.q is not None and filters.q.strip():
        conditions += search_conditions(filters.q)
    return conditions


def _from_comics[*Ts](query: Select[*Ts], filters: Filters) -> Select[*Ts]:
    return (
        query.select_from(Comic)
        .outerjoin(ReadingProgress, ReadingProgress.comic_id == Comic.id)
        .where(*_conditions(filters))
    )


def _ordering(sort: Sort, order: Order | None) -> list[ColumnElement[Any]]:
    """Every order ends with the id, so that pages neither repeat nor miss comics."""
    order = sort_order(sort, order)

    def directed(*columns: Any) -> list[ColumnElement[Any]]:
        return [c.desc() if order is Order.DESC else c.asc() for c in columns]

    match sort:
        case Sort.SERIES:
            return [
                Comic.series_sort.is_(None),
                *directed(
                    Comic.series_sort,
                    Comic.volume_sort,
                    Comic.number_sort,
                    Comic.title_sort,
                    Comic.id,
                ),
            ]
        case Sort.TITLE:
            return directed(Comic.title_sort, Comic.id)
        case Sort.ADDED:
            return [*directed(Comic.added_at), Comic.title_sort.asc(), Comic.id.asc()]
        case Sort.LAST_READ:
            return [
                ReadingProgress.last_read_at.is_(None),
                *directed(ReadingProgress.last_read_at),
                Comic.title_sort.asc(),
                Comic.id.asc(),
            ]


class CatalogService:
    def __init__(self, sessions: sessionmaker[Session]) -> None:
        self._sessions = sessions

    def comics(
        self, filters: Filters, sort: Sort, order: Order | None, offset: int, limit: int
    ) -> tuple[int, list[Item]]:
        """How many comics match, and those of them from ``offset``."""
        columns = (
            Comic.id,
            Comic.library_id,
            Comic.relative_path,
            Comic.page_count,
            Comic.file_status,
            Comic.fingerprint,
            Library.type,
        )
        query = (
            _from_comics(select(*columns, ReadingProgress), filters)
            .join(Library, Library.id == Comic.library_id)
            .order_by(*_ordering(sort, order))
            .offset(offset)
            .limit(limit)
        )
        with self._sessions() as session:
            total = session.scalar(_from_comics(select(func.count()), filters)) or 0
            rows = session.execute(query).all()
            names = ("Title", "Series", "Volume", "Number", "Manga")
            fields = stored_fields(session, [row.id for row in rows], names)
            items = [
                Item(
                    row.id,
                    row.library_id,
                    fields[row.id].get("Title"),
                    fields[row.id].get("Series"),
                    fields[row.id].get("Volume"),
                    fields[row.id].get("Number"),
                    file_name(row.relative_path),
                    row.page_count,
                    row.file_status,
                    row.fingerprint,
                    reading_direction(fields[row.id].get("Manga"), row.type),
                    None
                    if row.ReadingProgress is None
                    else _progress(row.ReadingProgress, row.page_count),
                )
                for row in rows
            ]
        return total, items

    def series(
        self, library: int | None, q: str | None, offset: int, limit: int
    ) -> tuple[int, list[SeriesGroup]]:
        """The series among the matching comics, those with no series last, as one group.

        Names that differ only in case, accents or width are one series.
        """
        filters = Filters(library=library, q=q)
        key = Comic.series_sort
        grouped = _from_comics(
            select(
                key.label("series"),
                func.count().label("comics"),
                func.count().filter(~_finished()).label("unread"),
            ),
            filters,
        ).group_by(key)
        with self._sessions() as session:
            total = session.scalar(select(func.count()).select_from(grouped.subquery())) or 0
            groups = session.execute(
                grouped.order_by(key.is_(None), key).offset(offset).limit(limit)
            ).all()
            keys = [group.series for group in groups]
            among: ColumnElement[bool] = key.in_([k for k in keys if k is not None])
            if None in keys:
                among = among | key.is_(None)
            names = self._spellings(session, filters, among)
            covers = self._covers(session, filters, among)
        return total, [
            SeriesGroup(
                names.get(group.series),
                group.comics,
                group.unread,
                *covers.get(group.series, (None, None)),
            )
            for group in groups
        ]

    def _spellings(
        self, session: Session, filters: Filters, among: ColumnElement[bool]
    ) -> dict[str | None, str]:
        """The most common spelling of each series."""
        count = func.count()
        query = (
            _from_comics(select(Comic.series_sort, ComicField.value), filters)
            .join(ComicField, (ComicField.comic_id == Comic.id) & (ComicField.name == "Series"))
            .where(among)
            .group_by(Comic.series_sort, ComicField.value)
            .order_by(Comic.series_sort, count.desc(), ComicField.value)
        )
        names: dict[str | None, str] = {}
        for key, value in session.execute(query):
            # A comic with no series to sort by is in the nameless group, whatever its field.
            if key is not None:
                names.setdefault(key, value)
        return names

    def _covers(
        self, session: Session, filters: Filters, among: ColumnElement[bool]
    ) -> dict[str | None, tuple[int, str | None]]:
        """The first readable comic of each series, in reading order."""
        place = func.row_number().over(
            partition_by=Comic.series_sort,
            order_by=(Comic.volume_sort, Comic.number_sort, Comic.title_sort, Comic.id),
        )
        ranked = (
            _from_comics(
                select(Comic.series_sort, Comic.id, Comic.fingerprint, place.label("place")),
                filters,
            )
            .where(among, Comic.file_status == FileStatus.PRESENT)
            .subquery()
        )
        query = select(ranked).where(ranked.c.place == 1)
        return {row.series_sort: (row.id, row.fingerprint) for row in session.execute(query)}

    def comic(self, comic_id: int) -> Detail:
        with self._sessions() as session:
            # Both at once, as the library may be removed at any moment.
            query = (
                select(Comic, Library.type)
                .join(Library, Library.id == Comic.library_id)
                .where(Comic.id == comic_id)
            )
            found = session.execute(query).one_or_none()
            if found is None:
                raise NoSuchComicError
            comic, library_type = found
            progress = session.get(ReadingProgress, comic_id)
            rows = session.scalars(
                select(ComicField).where(ComicField.comic_id == comic_id).order_by(ComicField.name)
            )
            fields = {
                row.name: Field(row.value, Source(row.source).name.lower(), row.locked)
                for row in rows
            }
            manga = fields.get("Manga")
            return Detail(
                comic.id,
                comic.library_id,
                real_path(comic.relative_path),
                comic.format,
                comic.size,
                _modified(comic),
                comic.added_at,
                comic.page_count,
                comic.fingerprint,
                comic.file_status,
                comic.status_reason,
                reading_direction(None if manga is None else manga.value, library_type),
                None if progress is None else _progress(progress, comic.page_count),
                fields,
            )

    def set_progress(
        self,
        comic_id: int,
        page: int,
        finished: bool | None = None,
        reader: str | None = None,
        sequence: int | None = None,
    ) -> Progress:
        """Records the page a comic is at, counted from 0; see ``next_progress``."""
        with write_transaction(self._sessions) as session:
            comic = session.get(Comic, comic_id)
            if comic is None:
                raise NoSuchComicError
            row = session.get(ReadingProgress, comic_id)
            new = next_progress(
                None if row is None else _record(row),
                page,
                finished,
                comic.page_count,
                reader,
                sequence,
                datetime.now(UTC),
            )
            if new is None:
                assert row is not None
                return _progress(row, comic.page_count)
            if row is None:
                row = ReadingProgress(comic_id=comic_id)
                session.add(row)
            row.last_page, row.finished = new.last_page, new.finished
            row.last_read_at = new.last_read_at
            row.reader, row.sequence = new.reader, new.sequence
            return shown_progress(new, comic.page_count)

    def remove_missing(self, comic_id: int) -> None:
        """Removes the record of a comic whose file is missing. No file is touched."""
        with write_transaction(self._sessions) as session:
            comic = session.get(Comic, comic_id)
            if comic is None:
                raise NoSuchComicError
            if comic.file_status is not FileStatus.MISSING:
                raise ComicNotMissingError
            session.delete(comic)


def _modified(comic: Comic) -> datetime | None:
    # A folder's number is a signature of its images, not a time.
    if comic.format is ComicFormat.FOLDER:
        return None
    try:
        return datetime.fromtimestamp(comic.mtime_ns / 1e9, UTC)
    except OverflowError, ValueError, OSError:
        return None
