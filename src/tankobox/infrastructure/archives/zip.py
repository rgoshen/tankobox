"""ZIP comics (CBZ), read through a seekable stream only."""

import zipfile
from typing import BinaryIO

from tankobox.application.ports.comics import Limits, UnreadableComic
from tankobox.domain.comic import ComicFormat
from tankobox.infrastructure.archives.base import (
    CHUNK,
    ArchiveReader,
    Entry,
    GuardedStream,
    translated,
)

# Python unpacks bzip2, LZMA and Zstandard members without bound, whatever size they declare.
_METHODS = frozenset({zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED})
_ENCRYPTED = 0x1
_UTF8_NAME = 0x800
_TOO_MANY = "it holds too many files"


def _check_end_record(stream: BinaryIO, limits: Limits) -> int | None:
    """Refuse an index too large to read, and return how far the ZIP is from the file's start.

    ``zipfile`` makes an object for every entry as it opens, so the end record is checked first.
    Its count can understate, so the index's size is bounded too. None if there is no end record.
    These are ``zipfile``'s own private helpers, so that both read the same record.
    """
    record = zipfile._EndRecData(stream)  # type: ignore[attr-defined]
    if record is None:
        return None
    if record[zipfile._ECD_ENTRIES_TOTAL] > limits.max_entries:  # type: ignore[attr-defined]
        raise UnreadableComic(_TOO_MANY)
    size: int = record[zipfile._ECD_SIZE]  # type: ignore[attr-defined]
    if size > limits.max_index_bytes:
        raise UnreadableComic("its index is too large")
    offset: int = record[zipfile._ECD_OFFSET]  # type: ignore[attr-defined]
    location: int = record[zipfile._ECD_LOCATION]  # type: ignore[attr-defined]
    return location - size - offset


def open_index(stream: GuardedStream, limits: Limits, *, local: bool) -> zipfile.ZipFile | None:
    """The ZIP index, or None unless the file is a ZIP from its very first byte.

    ``zipfile`` accepts anything in front of a ZIP, so a RAR, a PDF or a cut download with a ZIP
    stored inside it would otherwise open as that ZIP. A local file is known to start with a ZIP
    signature, so it is enough that the index is not shifted from where it says it is. A cloud
    file is not looked at first, so its first listed entry must be at the start.
    """
    with translated(stream, "the ZIP file is damaged"):
        try:
            source: BinaryIO = stream  # type: ignore[assignment]
            shift = _check_end_record(source, limits)
            archive = zipfile.ZipFile(source)
        except zipfile.BadZipFile:
            return None
    if local:
        return archive if shift == 0 else None
    if min((info.header_offset for info in archive.infolist()), default=0) != 0:
        return None
    return archive


def _name(info: zipfile.ZipInfo) -> str:
    """The entry's name, in the encoding its writer is likely to have used.

    ``zipfile`` reads every unmarked name as cp437, which scrambles Japanese names and so the
    page order, and the fingerprint with it. This must not change once comics are stored.
    """
    original = info.orig_filename.split("\0")[0]
    # A different ``filename`` came from the Unicode Path extra field.
    if info.flag_bits & _UTF8_NAME or info.filename != original:
        return info.filename
    raw = original.encode("cp437")
    for encoding in ("utf-8", "cp932"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            pass
    return original


class ZipReader(ArchiveReader):
    format = ComicFormat.CBZ

    def __init__(self, archive: zipfile.ZipFile, stream: GuardedStream, limits: Limits) -> None:
        super().__init__(limits, stream)
        self._archive = archive
        infos = archive.infolist()
        self._check_count(len(infos))
        if any(info.flag_bits & _ENCRYPTED for info in infos):
            raise UnreadableComic("it is password protected")
        if any(info.compress_type not in _METHODS for info in infos):
            raise UnreadableComic("it uses a kind of ZIP compression that is not supported")
        self._set_entries(
            [
                Entry(_name(info), info.file_size, info.CRC, info)
                for info in infos
                if not info.is_dir()
            ]
        )

    def _read(self, entry: Entry, limit: int) -> bytes:
        assert isinstance(entry.key, zipfile.ZipInfo)
        with self._archive.open(entry.key) as member:
            return self._join(iter(lambda: member.read(CHUNK), b""), limit)
