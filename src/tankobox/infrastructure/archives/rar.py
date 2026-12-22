"""RAR comics (CBR), which need a local file. See ``docs/spikes/kcc-and-cbr.md``.

``rarfile`` reads the index and the uncompressed files; ``unar`` unpacks everything else, to a
pipe. Some of what is used here (``info_callback``'s headers and their fields, ``Blake2SP``,
``rar3_decompress``) is not part of ``rarfile``'s documented interface, so its version is pinned.
"""

import functools
import os
import select
import subprocess
import zlib
from collections.abc import Generator, Iterator
from contextlib import suppress
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Any, Self

import rarfile  # type: ignore[import-untyped]

from tankobox.domain.comic import ComicFormat
from tankobox.infrastructure.archives.base import (
    CHUNK,
    ComicReader,
    Entry,
    Limits,
    MissingToolError,
    UnreadableComic,
)

UNAR = "unar"
# The longest unar may go without sending anything.
UNAR_TIMEOUT = 60.0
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


class _TimedOutError(UnreadableComic):
    def __init__(self) -> None:
        super().__init__("unpacking it took too long")


class _Unar:
    """A running ``unar`` that writes what it unpacks to a pipe. Leaving the block stops it."""

    def __init__(self, path: Path, *options: str, members: tuple[str, ...] = ()) -> None:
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

    def chunks(self, size: int) -> Iterator[bytes]:
        """Up to ``size`` bytes of output, fewer if it ends first."""
        assert self._process.stdout is not None
        descriptor = self._process.stdout.fileno()
        while size > 0:
            if not select.select([descriptor], [], [], UNAR_TIMEOUT)[0]:
                raise _TimedOutError
            chunk = os.read(descriptor, min(size, CHUNK))
            if not chunk:
                return
            size -= len(chunk)
            yield chunk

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


class RarReader(ComicReader):
    format = ComicFormat.CBR

    def __init__(self, path: Path, limits: Limits) -> None:
        super().__init__(limits)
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
        # The index gives no checksum for a repeat, so the fingerprint reads it.
        target = self._targets.get(member.number)
        size = None if target is None else target.info.file_size
        return Entry(info.filename, size, None, member)

    def _read(self, entry: Entry, limit: int) -> bytes:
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
            with _Unar(self._path, "-indexes", members=(str(member.number),)) as unar:
                data = self._join(unar.chunks(info.file_size + 1), limit + 1)
        if not _matches(info, data):
            self._check_storage()
            raise UnreadableComic(_DAMAGED)
        return data

    def _check_storage(self) -> None:
        """Raise ``OSError`` if the archive itself cannot be read, which ``unar`` does not say."""
        with self._path.open("rb") as file:
            while file.read(CHUNK):
                pass

    def _unpack(self, pages: dict[int, int]) -> Iterator[tuple[int, bytes]]:
        """Page index and bytes from one run of ``unar``, stopping at the first thing amiss.

        ``pages`` maps a member's number to its page index.
        """
        repeated = {target.number for target in self._targets.values()}
        kept: dict[int, bytes] = {}
        with _Unar(self._path) as unar:
            for member in self._members:
                info = member.info
                if _is_repeat(info):
                    target = self._targets.get(member.number)
                    if member.number in pages and target is not None and target.number in kept:
                        yield pages[member.number], kept[target.number]
                    continue
                if not info.is_file():
                    continue
                if member.number in pages or member.number in repeated:
                    data = b"".join(unar.chunks(info.file_size))
                    if not _matches(info, data):
                        return
                    if member.number in repeated:
                        kept[member.number] = data
                    if member.number in pages:
                        yield pages[member.number], data
                elif sum(map(len, unar.chunks(info.file_size))) != info.file_size:
                    return

    def _read_pages(self) -> Generator[tuple[int, bytes | None]]:
        pages = {}
        for index, entry in enumerate(self._entries):
            assert isinstance(entry.key, _Member)
            pages[entry.key.number] = index
        wanted = set(pages.values())
        try:
            with self._translated():
                for index, data in self._unpack(pages):
                    wanted.remove(index)
                    yield index, data
        except _TimedOutError:
            yield from ((index, None) for index in sorted(wanted))
            return
        except UnreadableComic:
            pass
        if not wanted:
            return
        # The stream only splits by the listed sizes, so after one bad file nothing later in it
        # can be trusted. Read what is left one file at a time.
        self._check_storage()
        hung = False
        for index in sorted(wanted):
            page: bytes | None = None
            # One hang is enough: waiting it out again for every page could take hours.
            if not hung:
                try:
                    page = self.read_page(index)
                except _TimedOutError:
                    hung = True
                except UnreadableComic:
                    pass
            yield index, page
