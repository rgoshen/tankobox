"""Browsing and searching comics, reading progress, and removing missing ones.

A comic's search rows are written in the transaction that changes its fields or path: the
scanner through ``search_index.write``, anything else through ``reindex``. A trigger removes a
comic's index rows with it.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import partial

from tankobox.application.ports.catalog import (
    CatalogRepositories,
    ComicRecord,
    ListedComic,
    Removal,
    SearchRepositories,
    SeriesGroup,
)
from tankobox.application.ports.unit_of_work import UnitOfWork
from tankobox.domain.browsing import (
    Filters,
    Order,
    Progress,
    ProgressRecord,
    Sort,
    Taken,
    next_progress,
    reading_key,
    shown_progress,
    sorting,
)
from tankobox.domain.comic import ComicFormat, FileStatus
from tankobox.domain.search import (
    SEARCHED_FIELDS,
    Document,
    ReadingDirection,
    file_name,
    reading_direction,
    real_path,
    search_document,
)

# The fields a list shows, or needs to say which way a comic is read.
_LISTED_FIELDS = ("Title", "Series", "Volume", "Number", "Manga")


def _progress_rule(
    stored: ProgressRecord | None,
    page_count: int | None,
    counted: bool,
    *,
    page: int,
    finished: bool | None,
    reader: str | None,
    sequence: int | None,
    reading: str | None,
    past: bool,
    mark: bool,
    age: timedelta | None,
    after: int,
    now: datetime,
) -> Taken | None:
    """``next_progress``, in the order the repository gives what it has read."""
    return next_progress(
        stored,
        page_count,
        page=page,
        finished=finished,
        reader=reader,
        sequence=sequence,
        reading=reading,
        past=past,
        mark=mark,
        age=age,
        after=after,
        counted=counted,
        now=now,
    )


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


class ComicFileChangedError(CatalogError):
    status, code, detail = 409, "file_changed", "This comic's file has changed."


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
    added_at: datetime
    read_count: int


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
    reads: list[datetime]


def _item(comic: ListedComic) -> Item:
    return Item(
        comic.id,
        comic.library_id,
        comic.fields.get("Title"),
        comic.fields.get("Series"),
        comic.fields.get("Volume"),
        comic.fields.get("Number"),
        file_name(comic.relative_path),
        comic.page_count,
        comic.file_status,
        comic.fingerprint,
        reading_direction(comic.fields.get("Manga"), comic.library_type),
        None if comic.progress is None else shown_progress(comic.progress, comic.page_count),
        comic.added_at,
        comic.read_count,
    )


def _modified(comic: ComicRecord) -> datetime | None:
    # A folder's number is a signature of its images, not a time.
    if comic.format is ComicFormat.FOLDER:
        return None
    try:
        return datetime.fromtimestamp(comic.mtime_ns / 1e9, UTC)
    except OverflowError, ValueError, OSError:
        return None


class CatalogService:
    def __init__(self, uow: UnitOfWork[CatalogRepositories]) -> None:
        self._uow = uow

    def comics(
        self,
        filters: Filters,
        sorts: Sequence[Sort],
        orders: Sequence[Order],
        offset: int,
        limit: int,
        utc_offset: int = 0,
    ) -> tuple[int, list[Item]]:
        """How many comics match, and those of them from ``offset``; see ``sorting``.

        ``utc_offset`` is how many minutes ahead of UTC the person's clock is, for where comics
        are ordered by the day.
        """
        with self._uow.read() as repos:
            total = repos.catalog.count(filters)
            comics = repos.catalog.matching(
                filters, sorting(sorts, orders), offset, limit, _LISTED_FIELDS, utc_offset
            )
        return total, [_item(comic) for comic in comics]

    def series(
        self, library: int | None, q: str | None, offset: int, limit: int
    ) -> tuple[int, list[SeriesGroup]]:
        """The series among the matching comics, those with no series last, as one group.

        Names that differ only in case, accents or width are one series.
        """
        with self._uow.read() as repos:
            return repos.catalog.series(Filters(library=library, q=q), offset, limit)

    def comic(self, comic_id: int) -> Detail:
        with self._uow.read() as repos:
            comic = repos.catalog.find(comic_id)
        if comic is None:
            raise NoSuchComicError
        fields = {
            field.name: Field(field.value, field.source.name.lower(), field.locked)
            for field in comic.fields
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
            reading_direction(None if manga is None else manga.value, comic.library_type),
            None if comic.progress is None else shown_progress(comic.progress, comic.page_count),
            fields,
            comic.reads,
        )

    def set_progress(
        self,
        comic_id: int,
        page: int,
        finished: bool | None = None,
        reader: str | None = None,
        sequence: int | None = None,
        fingerprint: str | None = None,
        reading: str | None = None,
        past: bool = False,
        age: timedelta | None = None,
        after: int = 0,
    ) -> Progress:
        """Records the page a comic is at, counted from 0; see ``next_progress``.

        With ``fingerprint``, that of the file the page is in, nothing is stored if the comic
        has another file now. A report that says whether the comic is finished and names no
        file is a mark, made by a person who has not turned a page.
        """
        mark = finished is not None and fingerprint is None
        with self._uow.write() as repos:
            # In the transaction that stores, so that no scan can change the file between.
            if fingerprint is not None:
                comic = repos.catalog.find(comic_id)
                if comic is not None and comic.fingerprint != fingerprint:
                    raise ComicFileChangedError
            rule = partial(
                _progress_rule,
                page=page,
                finished=finished,
                reader=reader,
                sequence=sequence,
                reading=reading,
                past=past,
                mark=mark,
                age=age,
                after=after,
                now=datetime.now(UTC),
            )
            key = reading_key(reading, reader, mark=mark)
            state = repos.catalog.change_progress(comic_id, key, rule)
            if state is None:
                raise NoSuchComicError
        # Only a report that came too late stores nothing, so there is always a record.
        assert state.record is not None
        return shown_progress(state.record, state.page_count)

    def remove_missing(self, comic_id: int) -> None:
        """Removes the record of a comic whose file is missing. No file is touched."""
        with self._uow.write() as repos:
            match repos.catalog.remove_if_missing(comic_id):
                case Removal.NOT_FOUND:
                    raise NoSuchComicError
                case Removal.NOT_MISSING:
                    raise ComicNotMissingError
