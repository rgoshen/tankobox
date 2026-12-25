"""Checking a 7z's header before ``py7zr`` reads it.

``py7zr`` unpacks a compressed header, and lists every file in it, before anything can be asked of
it. It also asks its decoders for no more than the size declared, but for Zstandard, Deflate,
Deflate64, Brotli and PPMd the request is ignored or unproven, so one small block can fill the
memory. This reads the header first, with ``py7zr``'s own parsers, and refuses what is not bounded.
``py7zr``'s version is pinned because none of this is its documented interface.
"""

import io

from py7zr.archiveinfo import PackInfo, SignatureHeader, StreamsInfo, read_uint64
from py7zr.compressor import SupportedMethods
from py7zr.properties import (
    FILTER_ARM,
    FILTER_ARMTHUMB,
    FILTER_BZIP2,
    FILTER_COPY,
    FILTER_CRYPTO_AES256_SHA256,
    FILTER_DELTA,
    FILTER_LZMA,
    FILTER_LZMA2,
    FILTER_POWERPC,
    FILTER_SPARC,
    FILTER_X86,
    MAGIC_7Z,
    PROPERTY,
)

from tankobox.application.ports.comics import Limits, UnreadableComic
from tankobox.infrastructure.archives.base import GuardedStream

# Decoders that give no more than they are asked for.
_COMPRESSORS = frozenset({FILTER_COPY, FILTER_LZMA, FILTER_LZMA2, FILTER_BZIP2})
# Filters give out as much as they take in.
_FILTERS = frozenset(
    {
        FILTER_DELTA,
        FILTER_X86,
        FILTER_ARM,
        FILTER_ARMTHUMB,
        FILTER_POWERPC,
        FILTER_SPARC,
    }
)
# The signature header, after which every position in the file is counted.
_AFTER_HEADER = 32
_DAMAGED = "the CB7 file is damaged"
_UNSUPPORTED = "it uses a kind of 7Z compression that is not supported"
_TOO_LARGE = "its index is too large"


def check_header(stream: GuardedStream, limits: Limits) -> None:
    """Refuse a 7z whose header or page data ``py7zr`` could not unpack within ``limits``.

    Call within ``translated``: a damaged header raises whatever ``py7zr``'s parsers raise.
    """
    stream.seek(0)
    if stream.read(len(MAGIC_7Z)) != MAGIC_7Z:
        raise UnreadableComic(_DAMAGED)
    signature = SignatureHeader.retrieve(stream)  # type: ignore[arg-type]
    if signature.nextheadersize > limits.max_index_bytes:
        raise UnreadableComic(_TOO_LARGE)
    stream.seek(_AFTER_HEADER + signature.nextheaderofs)
    header = io.BytesIO(stream.read(signature.nextheadersize))
    kind = header.read(1)
    if kind == PROPERTY.ENCODED_HEADER:
        header = _unpack_header(stream, header, limits)
        kind = header.read(1)
    # An archive with nothing in it has no header at all.
    if kind == PROPERTY.HEADER:
        _check_contents(header, limits)
    elif kind:
        raise UnreadableComic(_DAMAGED)


def _unpack_header(stream: GuardedStream, header: io.BytesIO, limits: Limits) -> io.BytesIO:
    """The header that ``header`` describes, unpacked no further than the limit."""
    streams = _read_streams(header, limits)
    if streams.packinfo is None or streams.unpackinfo is None:
        raise UnreadableComic(_DAMAGED)
    # Every archiver writes the header as one block.
    if len(streams.unpackinfo.folders) != 1 or not streams.packinfo.packsizes:
        raise UnreadableComic(_DAMAGED)
    folder = streams.unpackinfo.folders[0]
    size = folder.unpacksizes[-1]
    if size > limits.max_index_bytes:
        raise UnreadableComic(_TOO_LARGE)
    stream.seek(_AFTER_HEADER + streams.packinfo.packpos)
    decompressor = folder.get_decompressor(streams.packinfo.packsizes[0])
    data = bytearray()
    while len(data) < size:
        before = (len(data), decompressor.consumed)
        data += decompressor.decompress(stream, max_length=size - len(data))
        if (len(data), decompressor.consumed) == before:
            raise UnreadableComic(_DAMAGED)
    return io.BytesIO(bytes(data))


def _check_contents(header: io.BytesIO, limits: Limits) -> None:
    kind = header.read(1)
    if kind == PROPERTY.MAIN_STREAMS_INFO:
        _read_streams(header, limits)
        kind = header.read(1)
    if kind == PROPERTY.FILES_INFO:
        _check_count(read_uint64(header), limits)


def _read_streams(header: io.BytesIO, limits: Limits) -> StreamsInfo:
    """The description of the packed blocks, once their number and methods are known to be safe."""
    start = header.tell()
    # Each block becomes several objects, so count them before they are all made.
    kind = header.read(1)
    if kind == PROPERTY.PACK_INFO:
        PackInfo.retrieve(header)
        kind = header.read(1)
    if kind == PROPERTY.UNPACK_INFO and header.read(1) == PROPERTY.FOLDER:
        _check_count(read_uint64(header), limits)
    header.seek(start)
    streams: StreamsInfo = StreamsInfo.retrieve(header)
    if streams.unpackinfo is not None:
        for folder in streams.unpackinfo.folders:
            _check_coders(folder.coders)
    return streams


def _check_count(count: int, limits: Limits) -> None:
    if count > limits.max_entries:
        raise UnreadableComic("it holds too many files")


def _check_coders(coders: list[dict[str, object]]) -> None:
    methods = [
        SupportedMethods.get_filter_id(coder)  # type: ignore[no-untyped-call]
        for coder in coders
    ]
    if FILTER_CRYPTO_AES256_SHA256 in methods:
        raise UnreadableComic("it is password protected")
    # One compressor only: a second would have to hold whatever the first gave it.
    if (
        any(method not in _COMPRESSORS | _FILTERS for method in methods)
        or sum(method in _COMPRESSORS for method in methods) > 1
        or any(coder["numinstreams"] != 1 or coder["numoutstreams"] != 1 for coder in coders)
    ):
        raise UnreadableComic(_UNSUPPORTED)
