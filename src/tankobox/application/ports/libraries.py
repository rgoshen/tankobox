"""What is kept about the libraries."""

from dataclasses import dataclass
from typing import Protocol

from tankobox.application.ports.folders import LibraryLocation, WriteAccess
from tankobox.application.ports.jobs import JobRepositories
from tankobox.domain.comic import LibraryStatus, LibraryType


@dataclass(frozen=True)
class LibraryInfo:
    id: int
    name: str
    type: LibraryType
    path: str
    status: LibraryStatus
    writable: bool
    writable_reason: str | None
    # Every comic of the library that is not missing.
    comic_count: int
    # Comics a scan found gone, waiting for the user to confirm it.
    pending_missing: int


@dataclass(frozen=True)
class NewLibrary:
    name: str
    type: LibraryType
    root_path: str
    writable: bool
    writable_reason: str | None


@dataclass(frozen=True)
class LocalLibrary:
    """A library in the libraries folder."""

    name: str
    root_path: str


class LibraryRepository(Protocol):
    def all(self) -> list[LibraryInfo]:
        """In the order added."""

    def find(self, library_id: int) -> LibraryInfo | None: ...

    def location(self, library_id: int) -> LibraryLocation | None: ...

    def local(self) -> list[LocalLibrary]:
        """In the order added."""

    def add(self, library: NewLibrary) -> int:
        """Returns its id, which no library has had before."""

    def change(self, library_id: int, name: str | None, type: LibraryType | None) -> bool:
        """None keeps the present value. False if there is no such library."""

    def record_access(self, library_id: int, access: WriteAccess | None) -> bool:
        """Keeps what a write test found; None keeps what was last known.

        False if there is no such library.
        """

    def approve_waiting(self, library_id: int) -> bool:
        """Confirms as gone the comics now waiting, by their ids, not just their number.

        False if there is no such library or none are waiting.
        """

    def remove(self, library_id: int) -> bool:
        """Removes the library and its comics' records. False if there is no such library."""


class LibraryRepositories(JobRepositories, Protocol):
    """What the libraries need of one transaction. Their jobs change with them."""

    @property
    def libraries(self) -> LibraryRepository: ...
