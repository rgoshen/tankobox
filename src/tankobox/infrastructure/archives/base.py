"""What every comic reader shares: errors, limits, the entry list and the fingerprint.

Comic files are untrusted. Readers enforce ``Limits`` on the bytes they really get, and never
write anything using a name taken from an archive.

Callers tell a damaged file from a library that has gone away by the exception. ``UnreadableComic``
means the file was read and is not a usable comic. An ``OSError`` (a disconnected share, a file that
disappeared or may not be opened) is passed on as it is: it says nothing about the comic.
"""

import errno
import hashlib
import io
import logging
import zlib
from abc import ABC, abstractmethod
from collections import defaultdict
from collections.abc import Callable, Generator, Iterable, Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import BinaryIO, Self

from tankobox.domain.comic import ComicFormat
from tankobox.domain.pages import page_entries, split_name

log = logging.getLogger(__name__)

CHUNK = 64 * 1024
# A real ComicInfo.xml is a few kilobytes.
MAX_COMICINFO_BYTES = 4 * 1024 * 1024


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


@dataclass(frozen=True)
class Entry:
    """One file inside a comic.

    ``size`` and ``crc`` are what the archive's index declares, or None where it does not say.
    ``key`` is the reader's own handle for it.
    """

    name: str
    size: int | None
    crc: int | None
    key: object = None


def is_storage_failure(error: OSError) -> bool:
    """True when the operating system failed, rather than a parser rejecting what it was given.

    Parsers raise ``OSError`` with no error number for bad data, and seeking to a nonsense offset
    that a damaged file declared gives ``EINVAL``.
    """
    return error.errno is not None and error.errno != errno.EINVAL


class GuardedStream(io.RawIOBase):
    """Remembers a failure of the storage, because parsing libraries swallow or rewrap it.

    ``zipfile`` reports a failed read as "not a zip file", for one. With ``silent`` set, a failed
    call returns nothing instead of raising, for libraries that read through C callbacks.
    """

    def __init__(self, raw: BinaryIO, *, silent: bool = False) -> None:
        super().__init__()
        self._raw = raw
        self.silent = silent
        self.failure: OSError | None = None

    def _call(self, action: Callable[[], int | bytes], nothing: int | bytes) -> int | bytes:
        try:
            return action()
        except OSError as error:
            if is_storage_failure(error):
                self.failure = error
            if self.silent:
                return nothing
            raise

    def read(self, size: int = -1) -> bytes:
        data = self._call(lambda: self._raw.read(size), b"")
        assert isinstance(data, bytes)
        return data

    def readinto(self, buffer: object) -> int:
        view = memoryview(buffer)  # type: ignore[arg-type]
        data = self.read(view.nbytes)
        view.cast("B")[: len(data)] = data
        return len(data)

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        position = self._call(lambda: self._raw.seek(offset, whence), 0)
        assert isinstance(position, int)
        return position

    def tell(self) -> int:
        position = self._call(self._raw.tell, 0)
        assert isinstance(position, int)
        return position

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def raise_failure(self) -> None:
        if self.failure is not None:
            raise self.failure

    def close(self) -> None:
        if not self.closed:
            self._raw.close()
        super().close()


@contextmanager
def translated(stream: GuardedStream | None, reason: str) -> Iterator[None]:
    """Turn whatever a parsing library raises on a bad file into ``UnreadableComic``.

    Storage failures come out as the ``OSError`` they were, even if the library swallowed them.
    """
    try:
        yield
    except UnreadableComic, ToolError, MemoryError:
        # None of the last two says anything about the comic.
        _raise_failure(stream)
        raise
    except OSError as error:
        _raise_failure(stream)
        if is_storage_failure(error):
            raise
        raise UnreadableComic(reason) from error
    except Exception as error:
        _raise_failure(stream)
        log.debug("%s", reason, exc_info=True)
        raise UnreadableComic(reason) from error
    else:
        _raise_failure(stream)


def _raise_failure(stream: GuardedStream | None) -> None:
    if stream is not None:
        stream.raise_failure()


def in_page_order(entries: Iterable[Entry]) -> list[Entry]:
    """The images among ``entries`` in reading order. Entries that share a name keep both."""
    entries = list(entries)
    by_name: defaultdict[str, list[Entry]] = defaultdict(list)
    for entry in entries:
        by_name[entry.name].append(entry)
    return [by_name[name].pop(0) for name in page_entries(entry.name for entry in entries)]


def _comicinfo_entry(entries: Iterable[Entry]) -> Entry | None:
    found = [
        (len(parts), number, entry)
        for number, entry in enumerate(entries)
        if (parts := split_name(entry.name))[-1].lower() == "comicinfo.xml"
        and not any(part == "__MACOSX" or part.startswith(".") for part in parts)
    ]
    return min(found, key=lambda item: item[:2])[2] if found else None


class ComicReader(ABC):
    """An open comic. Use as a context manager. ``pages`` names the pages in reading order.

    Every method raises ``UnreadableComic`` for a bad file, passes on ``OSError`` for a storage
    failure (see the module docstring), and raises ``ToolError`` for a fault of ours,
    ``MissingToolError`` among them.
    """

    format: ComicFormat
    pages: list[str]

    def __init__(self, limits: Limits, stream: GuardedStream | None = None) -> None:
        self.limits = limits
        self._stream = stream
        self._entries: list[Entry] = []
        self._info: Entry | None = None
        self.pages = []
        self._closed = False
        # What ``fingerprint`` found for pages the index has no checksum for.
        self._summed: dict[int, tuple[int, int]] = {}
        # Set when pages were given up as unreadable only because they took too long.
        self._timed_out = False
        self._running: list[Generator[tuple[int, bytes | None]]] = []

    def _set_entries(self, entries: list[Entry]) -> None:
        """Check what the index declares, then keep the pages in reading order."""
        self._check_count(len(entries))
        total = 0
        for entry in entries:
            size = entry.size or 0
            total += size
            if size > self.limits.max_page_bytes:
                raise UnreadableComic("a file inside it is too large")
        if total > self.limits.max_unpacked_bytes:
            raise UnreadableComic("it unpacks to too much data")
        self._entries = in_page_order(entries)
        if not self._entries:
            raise UnreadableComic("it has no images")
        self._info = _comicinfo_entry(entries)
        self.pages = [entry.name for entry in self._entries]

    def _check_count(self, count: int) -> None:
        if count > self.limits.max_entries:
            raise UnreadableComic("it holds too many files")

    def _join(self, chunks: Iterable[bytes], limit: int) -> bytes:
        """Collect ``chunks``, counting what actually arrives against ``limit``."""
        data = bytearray()
        for chunk in chunks:
            data += chunk
            if len(data) > limit:
                raise UnreadableComic("a file inside it is too large")
        return bytes(data)

    def _translated(self) -> AbstractContextManager[None]:
        return translated(self._stream, f"the {self.format.upper()} file is damaged")

    @abstractmethod
    def _read(self, entry: Entry, limit: int) -> bytes:
        """The bytes of one entry, no more than ``limit`` of them."""

    def _check_open(self) -> None:
        """A mistake of the caller's, which must not come out as a damaged comic."""
        if self._closed:
            raise ValueError("the comic is closed")

    def read_page(self, index: int) -> bytes:
        self._check_open()
        entry = self._entries[index]
        with self._translated():
            return self._read(entry, self.limits.max_page_bytes)

    def _page_or_none(self, index: int) -> bytes | None:
        try:
            return self.read_page(index)
        except UnreadableComic:
            return None

    def _read_pages(self) -> Generator[tuple[int, bytes | None]]:
        for index in range(len(self._entries)):
            yield index, self._page_or_none(index)

    def read_pages(self) -> Iterator[tuple[int, bytes | None]]:
        """Every page once with its index in ``pages``, in whatever order suits the archive.

        A page that cannot be read gives None. Closing the reader ends an unfinished run.
        """
        self._check_open()
        total = 0
        pages = self._read_pages()
        # Kept so that ``close`` can stop whatever is unpacking.
        self._running.append(pages)
        try:
            for index, data in pages:
                total += len(data or b"")
                if total > self.limits.max_unpacked_bytes:
                    raise UnreadableComic("it unpacks to too much data")
                yield index, data
        finally:
            pages.close()
            self._running.remove(pages)

    def comicinfo(self) -> bytes | None:
        """The ``ComicInfo.xml`` inside, or None. Raises ``UnreadableComic`` if it is damaged."""
        self._check_open()
        if self._info is None:
            return None
        with self._translated():
            return self._read(self._info, min(MAX_COMICINFO_BYTES, self.limits.max_page_bytes))

    def fingerprint(self) -> str:
        """``v1:`` and a SHA-256 over each page's size and CRC-32 in reading order.

        The values come from the archive's index. Pages it has none for are read.
        """
        self._check_open()
        sums = [(entry.size, entry.crc) for entry in self._entries]
        unknown = {i for i, (size, crc) in enumerate(sums) if size is None or crc is None}
        if unknown:
            for index, data in self.read_pages():
                if index not in unknown:
                    continue
                if data is None:
                    if self._timed_out:
                        raise UnpackTimeoutError
                    raise UnreadableComic("a page cannot be read")
                sums[index] = self._summed[index] = (len(data), zlib.crc32(data))
        text = "".join(f"{size}:{crc:08x}\n" for size, crc in sums)
        return f"v1:{hashlib.sha256(text.encode()).hexdigest()}"

    def unchanged(self, index: int, data: bytes) -> bool:
        """Whether a page read after ``fingerprint`` is the one the fingerprint was made from.

        Only says more than True for pages with no checksum in the index, such as a folder's:
        the others are checked against the index as they are read.
        """
        found = self._summed.get(index)
        return found is None or found == (len(data), zlib.crc32(data))

    def abort(self) -> None:
        """Stops, from another thread, whatever is being waited for, which then raises
        ``AbortedError``. Only a program that unpacks can hang, so most readers do nothing."""
        return None

    def close(self) -> None:
        self._closed = True
        for pages in self._running:
            pages.close()
        if self._stream is not None:
            self._stream.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()
