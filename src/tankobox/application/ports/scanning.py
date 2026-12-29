"""What the scanner asks of the database: the comics a library is known to have, what a scan
writes of them, and what is remembered until the next scan.

Every method works in the caller's transaction, and what the scanner decides while writing it
reads in that same transaction.
"""

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Protocol

from tankobox.application.ports.catalog import SearchRepositories
from tankobox.application.ports.folders import LibraryLocation
from tankobox.application.ports.jobs import JobRepositories
from tankobox.domain.comic import ComicFormat, FileStatus, LibraryStatus, LibraryType, Source
from tankobox.domain.merge import FieldValue
from tankobox.domain.scan_plan import KnownComic


@dataclass(frozen=True)
class ScannedLibrary:
    name: str
    type: LibraryType
    location: LibraryLocation
    # The size and modified time of each file the last finished scan could not read, by path.
    unread_files: Mapping[str, list[int]]
    # The comics a scan last asked about, and those of them the user has since confirmed.
    waiting_ids: Sequence[int]
    approved_ids: Sequence[int]
    # The folder has just moved: the scan keeps records apart and asks about everything
    # gone, until a finished scan settles it.
    just_moved: bool


@dataclass(frozen=True)
class KnownRecord:
    """What a scan keeps in hand of every comic of a library."""

    comic: KnownComic
    fingerprint: str | None
    # The library type the values from its name were worked out for.
    filename_type: LibraryType | None


@dataclass(frozen=True)
class FileContent:
    """What is kept of a comic's file, as it was last read."""

    relative_path: str
    disk_path: str
    format: ComicFormat
    size: int
    mtime_ns: int
    page_count: int | None
    fingerprint: str | None
    status: FileStatus
    status_reason: str | None


@dataclass(frozen=True)
class StoredComic:
    """A comic as it is in the transaction that is about to change it."""

    id: int
    relative_path: str
    fingerprint: str | None
    filename_type: LibraryType | None
    fields: Mapping[str, FieldValue]


@dataclass(frozen=True)
class Metadata:
    """A comic's fields, all of them, and where they sort it."""

    filename_type: LibraryType
    fields: Mapping[str, FieldValue]
    series_sort: str | None
    volume_sort: float
    number_sort: float
    title_sort: str


# Given a comic's id and its path, the path it is to have instead.
PlaceholderRule = Callable[[int, str], str]


class ScanRepository(Protocol):
    def fingerprints(self) -> set[str]:
        """Those of every library's comics, missing ones included."""

    def library_ids(self) -> list[int]:
        """In the order added."""

    def library(self, library_id: int) -> ScannedLibrary | None: ...

    def set_status(self, library_id: int, status: LibraryStatus) -> None: ...

    def known(self, library_id: int) -> list[KnownRecord]:
        """Every comic of the library, without its fields."""

    def record_disk_names(self, names: Mapping[int, str]) -> None:
        """Keeps the exact name on disk of each of these comics."""

    def typed_otherwise(self, library_id: int, type: LibraryType) -> list[int]:
        """The library's comics whose names were not read for this type of library."""

    def fields(self, comic_ids: Sequence[int]) -> dict[int, dict[str, FieldValue]]:
        """The fields of those of these comics that have any."""

    def comics(self, comic_ids: Sequence[int]) -> dict[int, StoredComic]:
        """Those of these comics that there still are, ready to be changed."""

    def existing(self, comic_ids: Sequence[int]) -> set[int]:
        """Those of these comics that there still are."""

    def add(self, library_id: int, content: FileContent) -> int:
        """Writes a new comic with no fields and returns its id, which no comic has had."""

    def add_many(self, library_id: int, contents: Sequence[FileContent]) -> list[int]:
        """Writes these new comics with no fields and gives their ids back in order,
        with one flush. None of them has had an id before.
        """

    def replace_content(self, comic_id: int, content: FileContent) -> None:
        """For a comic that ``comics`` gave in this transaction."""

    def mark_damaged(
        self, comic_id: int, disk_path: str, size: int, mtime_ns: int, reason: str
    ) -> None:
        """Keeps everything about a comic but what its file now is, which is unreadable."""

    def describe(self, comic_id: int, metadata: Metadata) -> None:
        """Gives a comic these fields and no others.

        For a comic that ``comics`` or ``add`` gave in this transaction, once.
        """

    def move_aside(self, comic_ids: Sequence[int], placeholder: PlaceholderRule) -> None:
        """Takes these comics, those that there still are, off their paths at once, so that
        others can take them. ``placeholder`` must only compute.
        """

    def remove(self, comic_id: int) -> None:
        """Removes a comic's records, if it is still there. Its path is free for a later
        ``move_aside`` or ``add``.
        """

    def with_progress_or_values_from(
        self, comic_ids: Sequence[int], sources: Collection[Source]
    ) -> set[int]:
        """Those of these comics that have reading progress, or a value from one of
        ``sources``.
        """

    def mark_missing(self, comic_ids: Sequence[int]) -> None: ...

    def record_scan(
        self,
        library_id: int,
        waiting: list[int],
        unread: Mapping[str, list[int]],
        *,
        settled: bool,
        kept: Sequence[int],
    ) -> None:
        """Keeps what a finished scan leaves for the next: the comics it asks about, the
        files it could not read, and the approvals of comics it could not decide, in
        ``kept`` — kept while the library is marked as just moved. ``settled`` clears the
        just-moved mark and spends every approval; what makes a scan settled is the
        scanner's rule, not this.
        """


class ScanRepositories(JobRepositories, SearchRepositories, Protocol):
    """What a scan needs of one transaction. It writes only while its job may."""

    @property
    def scans(self) -> ScanRepository: ...
