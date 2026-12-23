"""Opening comic files of every format, and what can be asked of an open one.

Comic files are untrusted. What opens them enforces ``Limits`` on the bytes it really gets.

Callers tell a damaged file from a library that has gone away by the exception. ``UnreadableComic``
means the file was read and is not a usable comic. An ``OSError`` (a disconnected share, a file that
disappeared or may not be opened) is passed on as it is: it says nothing about the comic.
"""

from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import BinaryIO, Protocol, Self

from tankobox.domain.comic import ComicFormat


class UnreadableComic(Exception):  # noqa: N818 (the name the design uses)
    """The file is damaged, unsupported or unsafe to read. ``reason`` can be shown to the user."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class NeedsLocalFile(UnreadableComic):
    """This kind of comic can't be read from a stream. It says nothing about the file."""


class PageChangedError(UnreadableComic):
    """The page is not the one the comic's fingerprint was made from."""


class UnpackTimeoutError(UnreadableComic):
    """Unpacking took too long, which a slow or busy machine can do to a good comic."""

    def __init__(self) -> None:
        super().__init__("unpacking it took too long")


class ToolError(RuntimeError):
    """Something of ours went wrong while reading. It says nothing about the comic."""


class AbortedError(ToolError):
    """The reader was told to stop, from another thread."""


class DecoderStoppedError(ToolError):
    """A decoding program was killed from outside, or had no room to write in."""


class MissingToolError(ToolError):
    """A program Tankobox needs is not installed. It says nothing about the comic."""


@dataclass(frozen=True)
class Limits:
    max_entries: int = 10_000
    max_unpacked_bytes: int = 8 * 1024**3
    max_page_bytes: int = 256 * 1024**2
    max_pixels: int = 200_000_000
    # An archive's own list of its files, which is read whole before anything in it.
    max_index_bytes: int = 4 * 1024**2


@dataclass(frozen=True)
class ComicSource:
    """A comic file. ``open`` returns a new seekable binary stream, which the reader closes.

    ``local_path`` is None when the file is only reachable through the stream, as cloud files are.
    """

    name: str
    open: Callable[[], BinaryIO]
    local_path: Path | None

    @classmethod
    def local(cls, path: Path) -> Self:
        return cls(path.name, lambda: path.open("rb"), path)


class ComicReader(Protocol):
    """An open comic. Use as a context manager. ``pages`` names the pages in reading order.

    Every method raises ``UnreadableComic`` for a bad file, passes on ``OSError`` for a storage
    failure, and raises ``ToolError`` for a fault of ours, ``MissingToolError`` among them.
    """

    @property
    def format(self) -> ComicFormat: ...

    @property
    def pages(self) -> list[str]: ...

    @property
    def limits(self) -> Limits: ...

    def read_page(self, index: int) -> bytes: ...

    def read_pages(self) -> Iterator[tuple[int, bytes | None]]:
        """Every page once with its index in ``pages``, in whatever order suits the archive.

        A page that cannot be read gives None. Closing the reader ends an unfinished run.
        """

    def comicinfo(self) -> bytes | None:
        """The ``ComicInfo.xml`` inside, or None. Raises ``UnreadableComic`` if it is damaged."""

    def fingerprint(self) -> str:
        """Names the comic's pages in reading order, whatever the file is called."""

    def unchanged(self, index: int, data: bytes) -> bool:
        """Whether a page read after ``fingerprint`` is the one the fingerprint was made from."""

    def abort(self) -> None:
        """Stops, from another thread, whatever is being waited for, which then raises
        ``AbortedError``.
        """

    def close(self) -> None: ...

    def __enter__(self) -> Self: ...

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        traceback: TracebackType | None,
    ) -> None: ...


class OpenComic(Protocol):
    def __call__(self, source: ComicSource, limits: Limits | None = None) -> ComicReader:
        """The reader for the file's format, which its contents say, not its name.

        Raises ``UnreadableComic`` for a file that is not a usable comic, ``OSError`` when the
        storage fails, and ``ToolError`` for a fault of ours, such as ``MissingToolError`` for a
        program that is not installed. The reader must be closed, which using it in ``with``
        does.
        """


class ParseComicInfo(Protocol):
    def __call__(self, xml: bytes) -> dict[str, str]:
        """The known fields of a ``ComicInfo.xml`` that have a value, keyed by element name.

        Raises ``UnreadableComic`` for one that can't be used.
        """
