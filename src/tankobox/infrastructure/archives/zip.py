"""ZIP comics (CBZ), read through a seekable stream only."""

import zipfile
from typing import BinaryIO

from tankobox.domain.comic import ComicFormat
from tankobox.infrastructure.archives.base import (
    CHUNK,
    ComicReader,
    Entry,
    GuardedStream,
    Limits,
    UnreadableComic,
    translated,
)

# Python unpacks bzip2, LZMA and Zstandard members without bound, whatever size they declare.
_METHODS = frozenset({zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED})
_ENCRYPTED = 0x1


def open_index(stream: GuardedStream) -> zipfile.ZipFile | None:
    """The ZIP index, or None unless the file is a ZIP from its very first byte.

    ``zipfile`` accepts anything in front of a ZIP, so a RAR, a PDF or a cut download with a ZIP
    stored inside it would otherwise open as that ZIP.
    """
    with translated(stream, "the ZIP file is damaged"):
        try:
            source: BinaryIO = stream  # type: ignore[assignment]
            archive = zipfile.ZipFile(source)
        except zipfile.BadZipFile:
            return None
    if min((info.header_offset for info in archive.infolist()), default=0) != 0:
        return None
    return archive


class ZipReader(ComicReader):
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
                Entry(info.filename, info.file_size, info.CRC, info)
                for info in infos
                if not info.is_dir()
            ]
        )

    def _read(self, entry: Entry, limit: int) -> bytes:
        assert isinstance(entry.key, zipfile.ZipInfo)
        with self._archive.open(entry.key) as member:
            return self._join(iter(lambda: member.read(CHUNK), b""), limit)
