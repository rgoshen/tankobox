"""Comics as they are listed and read. Every method works in the caller's transaction."""

from collections.abc import Collection, Sequence
from typing import Any

from sqlalchemy import ColumnElement, Select, func, select
from sqlalchemy.orm import Session

from tankobox.application.ports.catalog import (
    ComicRecord,
    ListedComic,
    ProgressRule,
    ReadingState,
    Removal,
    SeriesGroup,
    StoredField,
)
from tankobox.domain.browsing import Filters, Order, ProgressRecord, Sort, SortBy, Status
from tankobox.domain.comic import FileStatus, Source
from tankobox.domain.search import fold
from tankobox.infrastructure.search_index import search_conditions, stored_fields
from tankobox.infrastructure.tables import (
    Comic,
    ComicField,
    ComicRead,
    Library,
    ReadingProgress,
)


def _record(row: ReadingProgress) -> ProgressRecord:
    return ProgressRecord(
        row.last_page,
        row.finished,
        row.last_read_at,
        row.reader,
        row.sequence,
        row.status_changed_at,
        row.again,
    )


def _finished() -> ColumnElement[bool]:
    return func.coalesce(ReadingProgress.finished, False).is_(True)


def _status_condition(status: Status) -> ColumnElement[bool]:
    again = func.coalesce(ReadingProgress.again, False).is_(True)
    started = (func.coalesce(ReadingProgress.last_page, 0) > 0) | again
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


_TIMES = {
    Sort.ADDED: Comic.added_at,
    Sort.LAST_READ: ReadingProgress.last_read_at,
    Sort.STATUS_CHANGED: ReadingProgress.status_changed_at,
}


def _directed(order: Order, *columns: Any) -> list[ColumnElement[Any]]:
    return [c.desc() if order is Order.DESC else c.asc() for c in columns]


def _compared(by: SortBy) -> list[ColumnElement[Any]]:
    """All that a sort compares by, with the comics that have no value last, whichever way
    round."""
    match by.sort:
        case Sort.SERIES:
            columns = (
                Comic.series_sort,
                Comic.volume_sort,
                Comic.number_sort,
                Comic.title_sort,
                Comic.id,
            )
            return [Comic.series_sort.is_(None), *_directed(by.order, *columns)]
        case Sort.TITLE:
            return _directed(by.order, Comic.title_sort)
        case time:
            column = _TIMES[time]
            return [column.is_(None), *_directed(by.order, column)]


def _tying(by: SortBy, utc_offset: int) -> list[ColumnElement[Any]]:
    """What a sort that another follows compares by: little enough that comics can tie, or the
    next would never show. The series alone, and the day of a time."""
    match by.sort:
        case Sort.SERIES:
            return [Comic.series_sort.is_(None), *_directed(by.order, Comic.series_sort)]
        case Sort.TITLE:
            return _directed(by.order, Comic.title_sort)
        case time:
            column = _TIMES[time]
            day = func.date(column, f"{utc_offset:+d} minutes")
            return [column.is_(None), *_directed(by.order, day)]


def _ordering(sorts: Sequence[SortBy], utc_offset: int) -> list[ColumnElement[Any]]:
    """Every order ends with the id, so that pages neither repeat nor miss comics."""
    *earlier, last = sorts
    columns = [column for by in earlier for column in _tying(by, utc_offset)]
    columns += _compared(last)
    if last.sort is not Sort.SERIES:
        if earlier:
            # What still ties is in the library's usual order, by what is not sorted by yet.
            used = {by.sort for by in sorts}
            if Sort.SERIES not in used:
                columns += [Comic.series_sort.is_(None), Comic.series_sort.asc()]
            columns += [Comic.volume_sort.asc(), Comic.number_sort.asc()]
            if Sort.TITLE not in used:
                columns.append(Comic.title_sort.asc())
            columns.append(Comic.id.asc())
        elif last.sort is Sort.TITLE:
            columns += _directed(last.order, Comic.id)
        else:
            columns += [Comic.title_sort.asc(), Comic.id.asc()]
    return columns


class SqliteCatalog:
    def __init__(self, session: Session) -> None:
        self._session = session

    def count(self, filters: Filters) -> int:
        return self._session.scalar(_from_comics(select(func.count()), filters)) or 0

    def matching(
        self,
        filters: Filters,
        sorts: Sequence[SortBy],
        offset: int,
        limit: int,
        field_names: Collection[str],
        utc_offset: int = 0,
    ) -> list[ListedComic]:
        columns = (
            Comic.id,
            Comic.library_id,
            Comic.relative_path,
            Comic.page_count,
            Comic.file_status,
            Comic.fingerprint,
            Comic.added_at,
            Library.type,
        )
        query = (
            _from_comics(select(*columns, ReadingProgress), filters)
            .join(Library, Library.id == Comic.library_id)
            .order_by(*_ordering(sorts, utc_offset))
            .offset(offset)
            .limit(limit)
        )
        rows = self._session.execute(query).all()
        ids = [row.id for row in rows]
        fields = stored_fields(self._session, ids, field_names)
        # One query for the page, not one for each comic.
        counted = (
            select(ComicRead.comic_id, func.count())
            .where(ComicRead.comic_id.in_(ids))
            .group_by(ComicRead.comic_id)
        )
        reads = {comic_id: count for comic_id, count in self._session.execute(counted)}
        return [
            ListedComic(
                row.id,
                row.library_id,
                row.relative_path,
                row.page_count,
                row.file_status,
                row.fingerprint,
                row.type,
                None if row.ReadingProgress is None else _record(row.ReadingProgress),
                row.added_at,
                reads.get(row.id, 0),
                fields[row.id],
            )
            for row in rows
        ]

    def series(self, filters: Filters, offset: int, limit: int) -> tuple[int, list[SeriesGroup]]:
        key = Comic.series_sort
        grouped = _from_comics(
            select(
                key.label("series"),
                func.count().label("comics"),
                func.count().filter(~_finished()).label("unread"),
            ),
            filters,
        ).group_by(key)
        total = self._session.scalar(select(func.count()).select_from(grouped.subquery())) or 0
        groups = self._session.execute(
            grouped.order_by(key.is_(None), key).offset(offset).limit(limit)
        ).all()
        keys = [group.series for group in groups]
        among: ColumnElement[bool] = key.in_([k for k in keys if k is not None])
        if None in keys:
            among = among | key.is_(None)
        names = self._spellings(filters, among)
        covers = self._covers(filters, among)
        return total, [
            SeriesGroup(
                names.get(group.series),
                group.comics,
                group.unread,
                *covers.get(group.series, (None, None)),
            )
            for group in groups
        ]

    def _spellings(self, filters: Filters, among: ColumnElement[bool]) -> dict[str | None, str]:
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
        for key, value in self._session.execute(query):
            # A comic with no series to sort by is in the nameless group, whatever its field.
            if key is not None:
                names.setdefault(key, value)
        return names

    def _covers(
        self, filters: Filters, among: ColumnElement[bool]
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
        return {row.series_sort: (row.id, row.fingerprint) for row in self._session.execute(query)}

    def find(self, comic_id: int) -> ComicRecord | None:
        # Both at once, as the library may be removed at any moment.
        query = (
            select(Comic, Library.type)
            .join(Library, Library.id == Comic.library_id)
            .where(Comic.id == comic_id)
        )
        found = self._session.execute(query).one_or_none()
        if found is None:
            return None
        comic, library_type = found
        progress = self._session.get(ReadingProgress, comic_id)
        rows = self._session.scalars(
            select(ComicField).where(ComicField.comic_id == comic_id).order_by(ComicField.name)
        )
        reads = self._session.scalars(
            select(ComicRead.read_at)
            .where(ComicRead.comic_id == comic_id)
            .order_by(ComicRead.read_at.desc(), ComicRead.id.desc())
        )
        return ComicRecord(
            comic.id,
            comic.library_id,
            comic.relative_path,
            comic.format,
            comic.size,
            comic.mtime_ns,
            comic.added_at,
            comic.page_count,
            comic.fingerprint,
            comic.file_status,
            comic.status_reason,
            library_type,
            None if progress is None else _record(progress),
            [StoredField(row.name, row.value, Source(row.source), row.locked) for row in rows],
            list(reads),
        )

    def change_progress(
        self, comic_id: int, reading: str | None, rule: ProgressRule
    ) -> ReadingState | None:
        comic = self._session.get(Comic, comic_id)
        if comic is None:
            return None
        row = self._session.get(ReadingProgress, comic_id)
        stored = None if row is None else _record(row)
        counted = reading is not None and (
            self._session.scalar(
                select(ComicRead.id).where(
                    ComicRead.comic_id == comic_id, ComicRead.reading == reading
                )
            )
            is not None
        )
        taken = rule(stored, comic.page_count, counted)
        if taken is None:
            return ReadingState(stored, comic.page_count)
        new = taken.record
        if row is None:
            row = ReadingProgress(comic_id=comic_id)
            self._session.add(row)
        row.last_page, row.finished = new.last_page, new.finished
        row.last_read_at = new.last_read_at
        row.status_changed_at = new.status_changed_at
        row.reader, row.sequence = new.reader, new.sequence
        row.again = new.again
        if (read := taken.read) is not None:
            self._session.add(
                ComicRead(comic_id=comic_id, read_at=read.read_at, reading=read.reading)
            )
        self._session.flush()
        return ReadingState(new, comic.page_count)

    def remove_if_missing(self, comic_id: int) -> Removal:
        comic = self._session.get(Comic, comic_id)
        if comic is None:
            return Removal.NOT_FOUND
        if comic.file_status is not FileStatus.MISSING:
            return Removal.NOT_MISSING
        self._session.delete(comic)
        self._session.flush()
        return Removal.REMOVED
