"""7Z comics (CB7), read through a seekable stream only.

py7zr pushes data into writers it is given, so it runs on its own thread and hands over one file at
a time. A 7z is usually solid, and this way it is unpacked once without holding it all in memory.
Nothing is written to disk. Each unpacking opens its own stream, so other reads can go on while
one is running.
"""

import queue
import threading
import zlib
from collections.abc import Callable, Generator, Iterator
from contextlib import closing
from typing import BinaryIO

import py7zr
from py7zr.helpers import get_sanitized_output_path

from tankobox.application.ports.comics import Limits, UnreadableComic
from tankobox.domain.comic import ComicFormat
from tankobox.infrastructure.archives.base import ArchiveReader, Entry, GuardedStream, translated
from tankobox.infrastructure.archives.sevenzip_header import check_header

_PROTECTED = "it is password protected"


class _StoppedError(Exception):
    """Nobody wants the rest, so the unpacking thread ends."""


class _Handover:
    """Passes each unpacked file from the py7zr thread to the reader, one at a time."""

    def __init__(self) -> None:
        self.items: queue.Queue[tuple[str, bytes] | BaseException | None] = queue.Queue(maxsize=1)
        self.stopped = threading.Event()

    def put(self, item: tuple[str, bytes] | BaseException | None) -> None:
        while not self.stopped.is_set():
            try:
                self.items.put(item, timeout=0.05)
                return
            except queue.Full:
                pass
        raise _StoppedError


class _Writer(py7zr.Py7zIO):
    def __init__(self, key: str, handover: _Handover, limit: int) -> None:
        self._key = key
        self._handover = handover
        self._limit = limit
        self._data = bytearray()

    def write(self, s: bytes | bytearray) -> int:
        if self._handover.stopped.is_set():
            raise _StoppedError
        self._data += s
        if len(self._data) > self._limit:
            raise UnreadableComic("a file inside it is too large")
        return len(s)

    def close(self) -> None:
        if not self._handover.stopped.is_set():
            self._handover.put((self._key, bytes(self._data)))

    def size(self) -> int:
        return len(self._data)

    def read(self, size: int | None = None) -> bytes:
        return b""

    def seek(self, offset: int, whence: int = 0) -> int:
        return 0

    def flush(self) -> None:
        pass


class _Factory(py7zr.WriterFactory):
    def __init__(self, handover: _Handover, limit: int) -> None:
        self._handover = handover
        self._limit = limit

    def create(self, filename: str) -> py7zr.Py7zIO:
        return _Writer(filename, self._handover, self._limit)


class SevenZipReader(ArchiveReader):
    format = ComicFormat.CB7

    def __init__(
        self, stream: GuardedStream, reopen: Callable[[], BinaryIO], limits: Limits
    ) -> None:
        super().__init__(limits, stream)
        self._reopen = reopen
        with self._translated(), self._open(stream) as archive:
            if archive.needs_password():
                raise UnreadableComic(_PROTECTED)
            listed = archive.list()
            self._solid = archive._is_solid()
            self._names = [info.filename for info in listed]
            self._check_count(len(listed))
            # Refuse a name that leads outside now, not halfway through reading.
            self._keys(None)
            self._set_entries(
                [
                    Entry(info.filename, info.uncompressed, info.crc32, number)
                    for number, info in enumerate(listed)
                    if info.is_file and not info.is_symlink
                ]
            )

    def _open(self, stream: GuardedStream) -> py7zr.SevenZipFile:
        check_header(stream, self.limits)
        stream.seek(0)
        try:
            return py7zr.SevenZipFile(
                stream,  # type: ignore[arg-type]
                max_extract_size=self.limits.max_unpacked_bytes,
            )
        except py7zr.PasswordRequired as error:
            raise UnreadableComic(_PROTECTED) from error

    def _keys(self, targets: set[str] | None) -> dict[str, int]:
        """The name py7zr will give each file's writer, mapped to the file's number.

        py7zr numbers repeats of a name among the files it is asked for, and refuses a name that
        leads outside the archive.
        """
        keys: dict[str, int] = {}
        seen: dict[str, int] = {}
        for number, name in enumerate(self._names):
            if targets is not None and name not in targets:
                continue
            repeat = seen.get(name)
            seen[name] = 0 if repeat is None else repeat + 1
            unique = name if repeat is None else f"{name}_{repeat}"
            key = get_sanitized_output_path(unique, None).as_posix()
            if key in keys:
                raise UnreadableComic("two files inside it have the same name")
            keys[key] = number
        return keys

    def _unpack(self, targets: set[str] | None) -> Iterator[tuple[int, bytes]]:
        """Each asked for file's number and bytes, in archive order, from one unpacking."""
        keys = self._keys(targets)
        handover = _Handover()
        with (
            closing(GuardedStream(self._reopen())) as stream,
            translated(stream, "the CB7 file is damaged"),
            self._open(stream) as archive,
        ):
            # py7zr gives up on everything at the first bad checksum. Without the stored values
            # it carries on, and ``_checked`` compares each file with the listing instead.
            for file in archive.files:
                file._file_info.pop("digest", None)
            factory = _Factory(handover, self.limits.max_page_bytes)

            def run() -> None:
                try:
                    try:
                        if targets is None:
                            archive.extractall(factory=factory)
                        else:
                            archive.extract(targets=targets, factory=factory)
                    except _StoppedError:
                        raise
                    except BaseException as error:
                        handover.put(error)
                    else:
                        handover.put(None)
                except _StoppedError:
                    pass

            thread = threading.Thread(target=run, name="unpack-7z", daemon=True)
            thread.start()
            try:
                while (item := handover.items.get()) is not None:
                    if isinstance(item, BaseException):
                        raise item
                    yield keys[item[0]], item[1]
            finally:
                handover.stopped.set()
                thread.join()

    @staticmethod
    def _checked(entry: Entry, data: bytes) -> bytes | None:
        if len(data) != entry.size or entry.crc not in (None, zlib.crc32(data)):
            return None
        return data

    def _read(self, entry: Entry, limit: int) -> bytes:
        with closing(self._unpack({entry.name})) as files:  # type: ignore[type-var]
            for number, data in files:
                if number == entry.key:
                    checked = self._checked(entry, data)
                    if checked is None or len(checked) > limit:
                        break
                    return checked
        raise UnreadableComic("a file inside it is damaged")

    def _read_pages(self) -> Generator[tuple[int, bytes | None]]:
        wanted = {entry.key: index for index, entry in enumerate(self._entries)}
        try:
            with self._translated(), closing(self._unpack(None)) as files:  # type: ignore[type-var]
                for number, data in files:
                    if (index := wanted.pop(number, None)) is not None:
                        yield index, self._checked(self._entries[index], data)
        except UnreadableComic:
            pass
        # Files compressed apart from the damage can still be read one by one. In a solid
        # archive everything after it is lost.
        for index in sorted(wanted.values()):
            yield index, None if self._solid else self._page_or_none(index)
