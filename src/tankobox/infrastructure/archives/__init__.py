"""Reading comic files of every format through one interface.

``open_comic`` picks the reader from the file's first bytes, never from its extension.
"""

from pathlib import Path

from tankobox.infrastructure.archives.base import (
    AbortedError,
    ComicReader,
    ComicSource,
    DecoderStoppedError,
    GuardedStream,
    Limits,
    MissingToolError,
    NeedsLocalFile,
    PageChangedError,
    ToolError,
    UnpackTimeoutError,
    UnreadableComic,
    translated,
)
from tankobox.infrastructure.archives.folder import FolderReader
from tankobox.infrastructure.archives.pdf import PdfReader
from tankobox.infrastructure.archives.rar import RarReader
from tankobox.infrastructure.archives.sevenzip import SevenZipReader
from tankobox.infrastructure.archives.zip import ZipReader, open_index

__all__ = [
    "AbortedError",
    "ComicReader",
    "ComicSource",
    "DecoderStoppedError",
    "Limits",
    "MissingToolError",
    "NeedsLocalFile",
    "PageChangedError",
    "ToolError",
    "UnpackTimeoutError",
    "UnreadableComic",
    "open_comic",
]

_ZIP = (b"PK\x03\x04", b"PK\x05\x06")
_RAR = b"Rar!\x1a\x07"
_7Z = b"7z\xbc\xaf\x27\x1c"
# PDF readers accept a little junk before the header, so it may start anywhere in this much.
_HEAD = 1024


def open_comic(source: Path | ComicSource, limits: Limits | None = None) -> ComicReader:
    """Open a comic for reading. A ``Path`` is a local file or folder of images.

    Raises ``UnreadableComic`` for a file that is not a usable comic, ``OSError`` when the storage
    fails, and ``ToolError`` for a fault of ours, such as ``MissingToolError`` for a program that
    is not installed (see ``base``). The reader must be closed, which using it in ``with`` does.
    """
    if isinstance(source, Path):
        source = ComicSource.local(source)
    limits = limits or Limits()
    if source.local_path is not None and source.local_path.is_dir():
        return FolderReader(source.local_path, limits)
    stream = GuardedStream(source.open())
    try:
        return _reader(source, stream, limits)
    except BaseException:
        stream.close()
        raise


def _reader(source: ComicSource, stream: GuardedStream, limits: Limits) -> ComicReader:
    # A cloud file is nearly always a ZIP, and asking for its index first saves a request.
    if (
        source.local_path is None
        and (archive := open_index(stream, limits, local=False)) is not None
    ):
        return ZipReader(archive, stream, limits)
    with translated(stream, "the file cannot be read"):
        stream.seek(0)
        head = stream.read(_HEAD)
    if head.startswith(_ZIP):
        if (
            source.local_path is not None
            and (archive := open_index(stream, limits, local=True)) is not None
        ):
            return ZipReader(archive, stream, limits)
        raise UnreadableComic("the ZIP file is damaged")
    if head.startswith(_RAR):
        if source.local_path is None:
            raise NeedsLocalFile("a RAR file can only be read from a local copy")
        # rarfile and unar open the file themselves.
        stream.close()
        return RarReader(source.local_path, limits)
    if head.startswith(_7Z):
        return SevenZipReader(stream, source.open, limits)
    if b"%PDF-" in head:
        return PdfReader(stream, limits)
    raise UnreadableComic("it is not a comic file Tankobox can read")
