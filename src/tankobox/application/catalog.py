"""Browsing and searching comics, reading progress, and removing missing ones.

The search tables are kept by ``reindex``, in the transaction that changes a comic, and by a
trigger that removes a comic's rows with it.
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Any

from sqlalchemy import (
    ColumnElement,
    Select,
    bindparam,
    column,
    func,
    select,
    table,
    text,
)
from sqlalchemy.orm import Session, sessionmaker

from tankobox.domain.comic import ComicFormat, FileStatus, Source
from tankobox.domain.search import (
    SEARCH_COLUMNS,
    SEARCHED_FIELDS,
    ReadingDirection,
    file_name,
    fold,
    parse_query,
    reading_direction,
    real_path,
    search_document,
)
from tankobox.infrastructure.db import write_transaction
from tankobox.infrastructure.tables import Comic, ComicField, Library, ReadingProgress

_COLUMNS = ", ".join(SEARCH_COLUMNS)
_INSERT_WORDS = text(
    f"INSERT INTO comic_search (rowid, {_COLUMNS})"
    f" VALUES (:id, {', '.join(f':{name}' for name in SEARCH_COLUMNS)})"
)
_INSERT_UNSPACED = text("INSERT INTO comic_search_trigram (rowid, text) VALUES (:id, :text)")
_DELETE_WORDS = text("DELETE FROM comic_search WHERE rowid = :id")
_DELETE_UNSPACED = text("DELETE FROM comic_search_trigram WHERE rowid = :id")
_STORED_WORDS = text(f"SELECT rowid, {_COLUMNS} FROM comic_search WHERE rowid IN :ids").bindparams(
    bindparam("ids", expanding=True)
)
_STORED_UNSPACED = text(
    "SELECT rowid, text FROM comic_search_trigram WHERE rowid IN :ids"
).bindparams(bindparam("ids", expanding=True))
_UNSPACED = table("comic_search_trigram", column("rowid"), column("text"))
# The trigram index only takes terms this long; shorter ones are looked for in every text.
_TRIGRAM = 3
# Ids in one query.
_CHUNK = 500


Document = tuple[dict[str, str], str]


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


def index(session: Session, documents: Mapping[int, Document]) -> None:
    """Writes the search tables for those of the comics whose text has changed."""
    ids = list(documents)
    stored: dict[int, tuple[object, ...]] = {}
    for start in range(0, len(ids), _CHUNK):
        chunk = {"ids": ids[start : start + _CHUNK]}
        texts = {row.rowid: row.text for row in session.execute(_STORED_UNSPACED, chunk)}
        for comic_id, *columns in session.execute(_STORED_WORDS, chunk):
            stored[comic_id] = (*columns, texts.get(comic_id))
    changed = [
        (comic_id, words, unspaced)
        for comic_id, (words, unspaced) in documents.items()
        if stored.get(comic_id) != (*(words[name] for name in SEARCH_COLUMNS), unspaced)
    ]
    if not changed:
        return
    removed = [{"id": comic_id} for comic_id, _, _ in changed]
    session.execute(_DELETE_WORDS, removed)
    session.execute(_DELETE_UNSPACED, removed)
    session.execute(_INSERT_WORDS, [{"id": i, **words} for i, words, _ in changed])
    session.execute(_INSERT_UNSPACED, [{"id": i, "text": text} for i, _, text in changed])


def reindex(session: Session, comic_id: int) -> None:
    """Brings the search tables up to date with a comic, as part of ``session``."""
    path = session.scalar(select(Comic.relative_path).where(Comic.id == comic_id))
    if path is None:
        return
    fields = _fields(session, [comic_id], SEARCHED_FIELDS)[comic_id]
    index(session, {comic_id: search_document(fields, path)})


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


class Status(StrEnum):
    """What comics can be listed by: how far they have been read, or what became of the file.

    A comic is ``read`` once finished, ``in_progress`` if a later page than the first has been
    reached, and otherwise ``unread``. ``missing`` and ``unreadable`` are about the file, and
    such a comic is also one of the three.
    """

    UNREAD = "unread"
    IN_PROGRESS = "in_progress"
    READ = "read"
    MISSING = "missing"
    UNREADABLE = "unreadable"


class Sort(StrEnum):
    SERIES = "series"
    TITLE = "title"
    ADDED = "added"
    LAST_READ = "last_read"


class Order(StrEnum):
    ASC = "asc"
    DESC = "desc"


@dataclass(frozen=True)
class Filters:
    library: int | None = None
    q: str | None = None
    # A series as ``series_list`` gives it; "" for comics that have none.
    series: str | None = None
    status: Status | None = None


@dataclass(frozen=True)
class Progress:
    page: int
    finished: bool
    last_read_at: datetime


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


def _progress(row: ReadingProgress, page_count: int | None) -> Progress:
    # The file may have been replaced by a shorter one. The stored page is kept, in case it
    # comes back.
    page = row.last_page if not page_count else min(row.last_page, page_count - 1)
    return Progress(page, row.finished, row.last_read_at)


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


def _search_conditions(q: str) -> list[ColumnElement[bool]]:
    terms = parse_query(q)
    matches = []
    if terms.words:
        # Quoted, so that nothing typed is read as FTS5's own syntax. No word holds a quote.
        matches.append(("comic_search", " ".join(f'"{word}"*' for word in terms.words)))
    if long := [term for term in terms.unspaced if len(term) >= _TRIGRAM]:
        matches.append(("comic_search_trigram", " ".join(f'"{term}"' for term in long)))
    conditions: list[ColumnElement[bool]] = [
        Comic.id.in_(
            text(f"SELECT rowid FROM {name} WHERE {name} MATCH :{name}")
            .bindparams(**{name: match})
            .columns(column("rowid"))
        )
        for name, match in matches
    ]
    conditions += [
        Comic.id.in_(
            select(_UNSPACED.c.rowid).where(_UNSPACED.c.text.contains(term, autoescape=True))
        )
        for term in terms.unspaced
        if len(term) < _TRIGRAM
    ]
    # Something was asked for, but nothing that can be looked for.
    return conditions or [Comic.id.is_(None)]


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
        conditions += _search_conditions(filters.q)
    return conditions


def _from_comics[*Ts](query: Select[*Ts], filters: Filters) -> Select[*Ts]:
    return (
        query.select_from(Comic)
        .outerjoin(ReadingProgress, ReadingProgress.comic_id == Comic.id)
        .where(*_conditions(filters))
    )


def _ordering(sort: Sort, order: Order | None) -> list[ColumnElement[Any]]:
    """Every order ends with the id, so that pages neither repeat nor miss comics."""
    if order is None:
        order = Order.DESC if sort in (Sort.ADDED, Sort.LAST_READ) else Order.ASC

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


def _fields(
    session: Session, ids: Sequence[int], names: Iterable[str]
) -> dict[int, dict[str, str]]:
    fields: dict[int, dict[str, str]] = {comic_id: {} for comic_id in ids}
    query = select(ComicField.comic_id, ComicField.name, ComicField.value).where(
        ComicField.comic_id.in_(ids), ComicField.name.in_(names)
    )
    for comic_id, name, value in session.execute(query):
        fields[comic_id][name] = value
    return fields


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
            fields = _fields(session, [row.id for row in rows], names)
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
        """Records the page a comic is at, counted from 0.

        Reaching the last page finishes the comic, and it stays finished; ``finished`` overrides
        both. A report from the same ``reader`` with a ``sequence`` no higher than the last one's
        arrived late, and changes nothing.
        """
        with write_transaction(self._sessions) as session:
            comic = session.get(Comic, comic_id)
            if comic is None:
                raise NoSuchComicError
            row = session.get(ReadingProgress, comic_id)
            if row is None:
                row = ReadingProgress(comic_id=comic_id, finished=False)
                session.add(row)
            elif (
                reader is not None
                and reader == row.reader
                and sequence is not None
                and row.sequence is not None
                and sequence <= row.sequence
            ):
                return _progress(row, comic.page_count)
            last = False
            # A count that is not known must not move the page.
            if comic.page_count:
                page = min(page, comic.page_count - 1)
                last = page == comic.page_count - 1
            row.last_page = page
            row.finished = (row.finished or last) if finished is None else finished
            row.last_read_at = datetime.now(UTC)
            # A report that says nothing of its order leaves the last one's to be compared with.
            if reader is not None and sequence is not None:
                row.reader, row.sequence = reader, sequence
            return Progress(row.last_page, row.finished, row.last_read_at)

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
