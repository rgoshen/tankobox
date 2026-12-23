"""What serving covers and pages needs: the comic's file, the page cache, the covers on disk,
the drawing and the JPEG XL decoder.
"""

from dataclasses import dataclass
from typing import Protocol

from tankobox.application.ports.folders import LibraryLocation
from tankobox.application.ports.jobs import JobRepositories
from tankobox.domain.comic import FileStatus


@dataclass(frozen=True)
class ComicFile:
    """What is kept of a comic's file and its library."""

    id: int
    library_id: int
    # The exact name on disk, for opening.
    disk_path: str
    fingerprint: str | None
    page_count: int | None
    size: int
    mtime_ns: int
    status: FileStatus
    # Whether its library is.
    offline: bool
    library: LibraryLocation


class ComicFileRepository(Protocol):
    def find(self, comic_id: int) -> ComicFile | None: ...


class ImageRepositories(JobRepositories, Protocol):
    """What covers and pages need of one transaction. A changed file has a scan queued."""

    @property
    def comic_files(self) -> ComicFileRepository: ...
