"""What serving covers and pages needs: the comic's file, the page cache, the covers on disk,
the drawing and the JPEG XL decoder.
"""

from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from enum import Enum
from pathlib import Path
from typing import Protocol

from tankobox.application.ports.folders import LibraryLocation
from tankobox.application.ports.jobs import JobRepositories
from tankobox.domain.comic import FileStatus
from tankobox.domain.image_rules import PageImage, Served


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


class Put(Enum):
    """What became of a file that was to be cached. Only ``STORED`` is true."""

    STORED = "stored"
    NO_ROOM = "no room"
    # The disk failed, which says nothing about how large the comic is.
    FAILED = "failed"

    def __bool__(self) -> bool:
        return self is Put.STORED


class PageCache(Protocol):
    """Unpacked and resized pages, a folder of files for each comic, by its key.

    It is limited in size, so anything in it may be gone when it is next asked for, and a disk
    that fails only means that nothing is kept. Safe to use from several threads.
    """

    @property
    def failing(self) -> bool:
        """Whether a write failed lately and none has worked since."""

    def pinned(self, key: str) -> AbstractContextManager[None]:
        """Keeps the comic from being removed while it is being worked on."""

    def has(self, key: str, name: str) -> bool: ...

    def get(self, key: str, name: str) -> bytes | None: ...

    def put(self, key: str, name: str, data: bytes) -> Put:
        """Stores the file in one step, or leaves nothing and says why."""

    def discard(self, key: str) -> None:
        """Removes a comic's files, whether or not it is in use."""


class CoverStore(Protocol):
    """Where covers are kept, by fingerprint.

    The cover job's note of a failure is read and written by the job itself, beside ``path``.
    Only the job uses it, and it reaches the cover through that path already, so methods for it
    here would add to the interface and take nothing from the job.
    """

    def path(self, fingerprint: str) -> Path:
        """Where the cover is, if it has been made. What is noted of it goes beside it."""

    def save(self, fingerprint: str, webp: bytes) -> Path:
        """Writes the cover in one step, so that it is never seen half written."""

    def read(self, fingerprint: str) -> bytes | None:
        """The cover. None if there is none, or one that may not be read, such as a file copied
        in by another user: drawing it again replaces it. Raises ``OSError`` for any other
        failure of the disk.
        """

    def can_save(self, fingerprint: str) -> bool:
        """Whether the folder the cover goes in can be written to."""

    def stored(self) -> list[str]:
        """The fingerprints that have a cover or a note of one kept here."""

    def remove(self, fingerprint: str) -> None:
        """Removes the cover and its note, if they are there."""


class PixelLimit(Protocol):
    @property
    def max_pixels(self) -> int: ...


class CoverSource(Protocol):
    """An open comic, as far as drawing its cover needs one."""

    @property
    def limits(self) -> PixelLimit: ...

    def read_page(self, index: int) -> bytes: ...

    def unchanged(self, index: int, data: bytes) -> bool:
        """Whether the page is the one the comic's fingerprint was made from."""


class Drawing(Protocol):
    """Decodes and draws a comic's images, which are untrusted.

    It raises what reading a comic raises, and ``OSError`` for a damaged image or a failed disk.
    """

    def make_cover(self, reader: CoverSource, stopped: Callable[[], bool] = ...) -> bytes:
        """The first page as a WebP within the cover's size.

        ``stopped``, if given, ends a wait for a decoder with an error.
        """

    def probe(self, data: bytes) -> PageImage | None:
        """Reads the header only. None if it is not an image that can be shown."""

    def resize(self, data: bytes, info: PageImage, width: int) -> bytes | None:
        """The image as a JPEG ``width`` wide. None if it is too large to resize."""

    def convert(self, data: bytes) -> Served:
        """A format browsers may not show, losslessly in one they do."""

    def decoder(self) -> str:
        """Names the version that draws, noted with a cover that could not be drawn."""


class JxlDecoder(Protocol):
    def to_png(self, data: bytes, max_pixels: int) -> bytes:
        """The image as a PNG, unless it moves or holds more than ``max_pixels``."""

    def abort(self) -> None:
        """Stops what is running, and refuses anything after."""
