"""What is kept about the comics for browsing and reading them, and the index for searching."""

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import Enum, auto
from typing import Protocol

from tankobox.domain.browsing import Filters, ProgressRecord, SortBy, Taken
from tankobox.domain.comic import ComicFormat, FileStatus, LibraryType, Source
from tankobox.domain.search import Document


@dataclass(frozen=True)
class ListedComic:
    id: int
    library_id: int
    relative_path: str
    page_count: int | None
    file_status: FileStatus
    fingerprint: str | None
    library_type: LibraryType
    progress: ProgressRecord | None
    added_at: datetime
    # How many times it was finished.
    read_count: int
    # Those of the asked-for fields that it has.
    fields: Mapping[str, str]


@dataclass(frozen=True)
class SeriesGroup:
    # None for the comics with no series.
    series: str | None
    count: int
    # Comics not finished.
    unread: int
    cover_comic_id: int | None
    cover_fingerprint: str | None


@dataclass(frozen=True)
class StoredField:
    name: str
    value: str
    source: Source
    locked: bool


@dataclass(frozen=True)
class ComicRecord:
    id: int
    library_id: int
    relative_path: str
    format: ComicFormat
    size: int
    mtime_ns: int
    added_at: datetime
    page_count: int | None
    fingerprint: str | None
    file_status: FileStatus
    status_reason: str | None
    library_type: LibraryType
    progress: ProgressRecord | None
    # In order of name.
    fields: list[StoredField]
    # When it was finished, each time, newest first.
    reads: list[datetime]


# Given what is stored of a comic's progress, its page count and whether the reading in hand has
# a read in its history, what is to be stored, or None to leave it.
ProgressRule = Callable[[ProgressRecord | None, int | None, bool], Taken | None]


@dataclass(frozen=True)
class ReadingState:
    """A comic's progress as it now stands."""

    # None only if nothing was stored and the rule asked for nothing to be.
    record: ProgressRecord | None
    page_count: int | None


class Removal(Enum):
    REMOVED = auto()
    NOT_FOUND = auto()
    NOT_MISSING = auto()


class CatalogRepository(Protocol):
    def count(self, filters: Filters) -> int:
        """How many comics match."""

    def matching(
        self,
        filters: Filters,
        sorts: Sequence[SortBy],
        offset: int,
        limit: int,
        field_names: Collection[str],
        utc_offset: int = 0,
    ) -> list[ListedComic]:
        """The matching comics from ``offset``, ordered by the sorts, the main one first: there
        must be at least one. Equal ones are always in the same order.

        A sort that another follows ties comics of one series, or of one day by a clock
        ``utc_offset`` minutes ahead of UTC.
        """

    def series(self, filters: Filters, offset: int, limit: int) -> tuple[int, list[SeriesGroup]]:
        """How many series the matching comics are of, and those from ``offset``.

        Comics with no series are one group, the last. A group has its most common spelling and,
        for its cover, its first readable comic.
        """

    def find(self, comic_id: int) -> ComicRecord | None: ...

    def change_progress(
        self, comic_id: int, reading: str | None, rule: ProgressRule
    ) -> ReadingState | None:
        """Stores what ``rule`` makes of the progress and history. None if there is no such comic.

        Use it in a write transaction, so that nothing changes between the two. ``rule`` must
        only compute, as it runs while the write lock is held. If it raises, nothing is stored.
        """

    def remove_if_missing(self, comic_id: int) -> Removal:
        """Removes a comic's records if its file is missing."""


class SearchIndex(Protocol):
    def source(self, comic_id: int) -> tuple[str, Mapping[str, str]] | None:
        """A comic's path and its searched fields, which are what it is indexed from."""

    def write(self, documents: Mapping[int, Document]) -> None:
        """Indexes these comics, leaving alone those whose text has not changed."""


class SearchRepositories(Protocol):
    """What indexing needs of one transaction, which is the one that changes the comic."""

    @property
    def search_index(self) -> SearchIndex: ...


class CatalogRepositories(SearchRepositories, Protocol):
    """What browsing and reading need of one transaction."""

    @property
    def catalog(self) -> CatalogRepository: ...
