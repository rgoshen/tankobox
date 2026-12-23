"""RAR comics (CBR), which need a local file. See ``docs/spikes/kcc-and-cbr.md``.

``rarfile`` reads the index and the uncompressed files; ``unar`` unpacks everything else, to a
pipe. Some of what is used here (``info_callback``'s headers and their fields, ``Blake2SP``,
``rar3_decompress``) is not part of ``rarfile``'s documented interface, so its version is pinned.
"""

import functools
import os
import selectors
import subprocess
import threading
import time
import zlib
from collections import Counter
from collections.abc import Generator, Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Any, Self

import rarfile  # type: ignore[import-untyped]

from tankobox.application.ports.comics import (
    AbortedError,
    Limits,
    MissingToolError,
    ToolError,
    UnpackTimeoutError,
    UnreadableComic,
)
from tankobox.domain.comic import ComicFormat
from tankobox.infrastructure.archives.base import CHUNK, ArchiveReader, Entry

UNAR = "unar"
# The longest unar may go without sending anything.
UNAR_TIMEOUT = 60.0
# The longest that reading a damaged archive page by page may take in all.
FALLBACK_TIMEOUT = 300.0
# The most bytes set aside while unpacking, for pages that are repeated later in the archive.
MAX_HELD_BYTES = 64 * 1024**2
# RAR 2.9 and later always write an end marker. RAR 2.x never does.
_WRITES_END_MARKER = 29
# A RAR5 entry that stands for a copy of an earlier file, as a hard link or a repeat.
_REPEATS = (4, 5)
_DAMAGED = "a file inside it is damaged"
_PROTECTED = "it is password protected"

# rarfile starts a program, with no time limit, to unpack a compressed comment while it reads the
# index. Comments are never used, so give it nothing to start.
rarfile.rar3_decompress = lambda *args, **kwargs: b""


@functools.cache
def _use_only_unar() -> None:
    # Without unar, uncompressed files can still be read, and unpacking reports what is missing.
    with suppress(rarfile.RarCannotExec):
        rarfile.tool_setup(
            unrar=False, unar=True, bsdtar=False, sevenzip=False, sevenzip2=False, force=True
        )


class _MismatchError(UnreadableComic):
    """What came out is not the file the header describes."""

    def __init__(self) -> None:
        super().__init__(_DAMAGED)


class _Unar:
    """A running ``unar`` that writes what it unpacks to a pipe. Leaving the block stops it."""

    def __init__(
        self,
        path: Path,
        *options: str,
        members: tuple[str, ...] = (),
        deadline: float | None = None,
    ) -> None:
        self._deadline = deadline
        # The absolute path and "--" keep a file name from being taken for an option.
        command = [UNAR, "-quiet", "-no-recursion", "-output-directory", "-", *options, "--"]
        command += [str(path.absolute()), *members]
        try:
            self._process = subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                bufsize=0,
            )
        except FileNotFoundError as error:
            raise MissingToolError("unar is not installed") from error
        except ValueError as error:
            raise ToolError("unar could not be started") from error

    def chunks(self, size: int) -> Iterator[bytes]:
        """Up to ``size`` bytes of output, fewer if it ends first."""
        assert self._process.stdout is not None
        descriptor = self._process.stdout.fileno()
        try:
            # Not ``select``, which fails for a descriptor numbered 1024 or higher.
            with selectors.DefaultSelector() as selector:
                selector.register(descriptor, selectors.EVENT_READ)
                while size > 0:
                    wait = UNAR_TIMEOUT
                    if self._deadline is not None:
                        wait = min(wait, self._deadline - time.monotonic())
                    if wait <= 0 or not selector.select(wait):
                        raise UnpackTimeoutError
                    chunk = os.read(descriptor, min(size, CHUNK))
                    if not chunk:
                        return
                    size -= len(chunk)
                    yield chunk
        except ValueError as error:
            raise ToolError("unar's output could not be read") from error

    def kill(self) -> None:
        self._process.kill()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        if self._process.poll() is None:
            self._process.kill()
        self._process.wait()
        assert self._process.stdout is not None
        self._process.stdout.close()


@dataclass(frozen=True)
class _Member:
    """A file header, and its place among them, which is also ``unar``'s number for it."""

    number: int
    info: Any


def _is_stored(info: Any) -> bool:
    return bool(info.compress_type == rarfile.RAR_M0)


def _is_repeat(info: Any) -> bool:
    return info.file_redir is not None and info.file_redir[0] in _REPEATS


def _matches(info: Any, data: bytes) -> bool:
    """Whether ``data`` is the file the header describes, by size and whichever checksum it has."""
    if len(data) != info.file_size:
        return False
    if info.CRC is not None:
        return bool(zlib.crc32(data) == info.CRC)
    expected = getattr(info, "blake2sp_hash", None)
    if expected is None:
        return True
    digest = rarfile.Blake2SP()
    digest.update(data)
    return bool(digest.digest() == expected)


class RarReader(ArchiveReader):
    format = ComicFormat.CBR

    def __init__(self, path: Path, limits: Limits) -> None:
        super().__init__(limits)
        self._lock = threading.Lock()
        self._unars: set[_Unar] = set()
        self._aborted = False
        _use_only_unar()
        self._path = path
        with self._translated():
            try:
                self._archive, blocks = self._index()
            except (rarfile.PasswordRequired, rarfile.RarWrongPassword) as error:
                raise UnreadableComic(_PROTECTED) from error
            # Before anything else: an encrypted index lists no files and raises nothing.
            if self._archive.needs_password():
                raise UnreadableComic(_PROTECTED)
            headers = [block for block in blocks if block.type == rarfile.RAR_BLOCK_FILE]
            self._check_whole(blocks, headers)
            self._members = [_Member(number, info) for number, info in enumerate(headers)]
            self._targets = self._find_targets()
            self._set_entries(
                [
                    self._entry(member)
                    for member in self._members
                    if member.info.is_file() and not getattr(member.info, "file_version", None)
                ]
            )

    def abort(self) -> None:
        with self._lock:
            self._aborted = True
            for unar in self._unars:
                unar.kill()

    def _check_aborted(self) -> None:
        if self._aborted:
            raise AbortedError("unpacking was stopped")

    @contextmanager
    def _unar(
        self, *options: str, members: tuple[str, ...] = (), deadline: float | None = None
    ) -> Iterator[_Unar]:
        """A run of ``unar`` that ``abort`` can stop. What it gave is then not to be trusted."""
        with self._lock:
            self._check_aborted()
            unar = _Unar(self._path, *options, members=members, deadline=deadline)
            self._unars.add(unar)
        try:
            with unar:
                yield unar
        except Exception:
            self._check_aborted()
            raise
        finally:
            with self._lock:
                self._unars.discard(unar)
        self._check_aborted()

    def _index(self) -> tuple[Any, list[Any]]:
        """The archive and every header in it."""
        blocks: list[Any] = []
        files = 0

        def collect(block: Any) -> None:
            nonlocal files
            files += block.type == rarfile.RAR_BLOCK_FILE
            self._check_count(files)
            blocks.append(block)

        # "strict" because by default a damaged archive just lists fewer files. "part_only"
        # keeps rarfile from going on to other files beside this one.
        archive = rarfile.RarFile(
            self._path, errors="strict", part_only=True, info_callback=collect
        )
        return archive, blocks

    def _check_whole(self, blocks: list[Any], headers: list[Any]) -> None:
        """Refuse a partly copied file, which otherwise opens as a shorter comic."""
        split = rarfile.RAR_FILE_SPLIT_BEFORE | rarfile.RAR_FILE_SPLIT_AFTER
        if any(info.flags & split for info in headers) or any(
            block.type == rarfile.RAR_BLOCK_MAIN and block.flags & rarfile.RAR_MAIN_VOLUME
            for block in blocks
        ):
            raise UnreadableComic("it is one part of a multi-part archive")
        if not headers:
            raise UnreadableComic("it has no files")
        size = self._path.stat().st_size
        cut = any(block.data_offset + block.add_size > size for block in blocks)
        ended = any(block.type == rarfile.RAR_BLOCK_ENDARC for block in blocks)
        newer = any(info.extract_version >= _WRITES_END_MARKER for info in headers)
        if cut or (newer and not ended):
            raise UnreadableComic("it is cut off, perhaps not fully copied")

    def _find_targets(self) -> dict[int, _Member]:
        """For each repeat, the earlier member whose bytes it stands for."""
        seen: dict[str, _Member] = {}
        targets: dict[int, _Member] = {}
        for member in self._members:
            if not _is_repeat(member.info):
                seen[member.info.filename] = member
            elif (target := seen.get(member.info.file_redir[2])) is not None:
                targets[member.number] = target
        return targets

    def _entry(self, member: _Member) -> Entry:
        info = member.info
        if not _is_repeat(info):
            return Entry(info.filename, info.file_size, info.CRC, member)
        # The index gives no checksum for a repeat, but its bytes are its target's. Where the
        # target has none either (Blake2), the fingerprint reads it.
        target = self._targets.get(member.number)
        if target is None:
            return Entry(info.filename, None, None, member)
        return Entry(info.filename, target.info.file_size, target.info.CRC, member)

    def _read(self, entry: Entry, limit: int) -> bytes:
        try:
            return self._extract(entry, limit)
        except _MismatchError:
            self._check_storage()
            raise

    def _extract(self, entry: Entry, limit: int, deadline: float | None = None) -> bytes:
        member = entry.key
        assert isinstance(member, _Member)
        if _is_repeat(member.info):
            if member.number not in self._targets:
                raise UnreadableComic(_DAMAGED)
            member = self._targets[member.number]
        info = member.info
        if info.file_size > limit:
            raise UnreadableComic("a file inside it is too large")
        if _is_stored(info):
            with self._archive.open(info) as file:
                data = self._join(iter(lambda: file.read(CHUNK), b""), limit)
        else:
            number = str(member.number)
            with self._unar("-indexes", members=(number,), deadline=deadline) as unar:
                data = self._join(unar.chunks(info.file_size + 1), limit + 1)
        if not _matches(info, data):
            raise _MismatchError
        return data

    def _check_storage(self) -> None:
        """Raise ``OSError`` if the archive itself cannot be read, which ``unar`` does not say."""
        with self._path.open("rb") as file:
            while file.read(CHUNK):
                pass

    def _unpack(self, pages: dict[int, int]) -> Iterator[tuple[int, bytes]]:
        """Page index and bytes from one run of ``unar``, stopping at the first thing amiss.

        ``pages`` maps a member's number to its page index. Repeats of files that were too large
        to hold are not given.
        """
        # How many repeats among the pages are still to come, for each file they stand for.
        repeats = Counter(
            target.number for number, target in self._targets.items() if number in pages
        )
        kept: dict[int, bytes] = {}
        held = 0
        with self._unar() as unar:
            for member in self._members:
                info, number = member.info, member.number
                if _is_repeat(info):
                    target = self._targets.get(number)
                    if number not in pages or target is None:
                        continue
                    repeats[target.number] -= 1
                    # Too much to keep, so it is left to be read on its own afterwards.
                    if (data := kept.get(target.number)) is None:
                        continue
                    if not repeats[target.number]:
                        held -= len(kept.pop(target.number))
                    yield pages[number], data
                elif not info.is_file():
                    continue
                elif number in pages or repeats[number]:
                    data = b"".join(unar.chunks(info.file_size))
                    if not _matches(info, data):
                        return
                    if repeats[number] and held + len(data) <= MAX_HELD_BYTES:
                        kept[number] = data
                        held += len(data)
                    if number in pages:
                        yield pages[number], data
                elif sum(map(len, unar.chunks(info.file_size))) != info.file_size:
                    return

    def _member(self, index: int) -> _Member:
        member = self._entries[index].key
        assert isinstance(member, _Member)
        return member

    def _source(self, index: int) -> int:
        """The number of the file whose bytes the page is."""
        member = self._member(index)
        return self._targets.get(member.number, member).number

    def _read_pages(self) -> Generator[tuple[int, bytes | None]]:
        pages = {self._member(index).number: index for index in range(len(self._entries))}
        wanted = set(pages.values())
        try:
            with self._translated():
                for index, data in self._unpack(pages):
                    wanted.remove(index)
                    yield index, data
        except UnpackTimeoutError:
            self._timed_out = True
            yield from ((index, None) for index in sorted(wanted))
            return
        except UnreadableComic:
            pass
        if wanted:
            yield from self._read_one_by_one(wanted)

    def _read_one_by_one(self, wanted: set[int]) -> Iterator[tuple[int, bytes | None]]:
        """The pages the single run did not give, each file unpacked once.

        That run's output only splits by the listed sizes, so after one bad file nothing later in
        it can be trusted. It also leaves out repeats of files too large to hold.
        """
        # Once for all of them, since it reads the whole archive.
        self._check_storage()
        spent = 0.0
        gave_up = False
        # The file last unpacked, and its bytes, for the other repeats of it.
        source: int | None = None
        page: bytes | None = None
        # In the order the files are stored: in a solid archive, nothing after the first bad one
        # can be had.
        for index in sorted(wanted, key=self._source):
            if self._source(index) == source:
                yield index, page
                continue
            source, page = self._source(index), None
            if not gave_up and spent < FALLBACK_TIMEOUT:
                started = time.monotonic()
                try:
                    with self._translated():
                        page = self._extract(
                            self._entries[index],
                            self.limits.max_page_bytes,
                            deadline=started + FALLBACK_TIMEOUT - spent,
                        )
                except UnpackTimeoutError:
                    # One hang is enough: waiting it out for every page could take hours.
                    gave_up = True
                    self._timed_out = True
                except UnreadableComic:
                    gave_up = self._archive.is_solid()
                spent += time.monotonic() - started
            yield index, page
