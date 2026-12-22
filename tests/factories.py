"""Small comics of every format, made from generated images.

Pages are numbered from 0 in reading order, and archives store them backwards, so a reader that
keeps the archive's order instead of page order fails.
"""

import random
import struct
import zipfile
import zlib
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

import py7zr
from PIL import Image, ImageDraw

PAGE_SIZE = (300, 450)
Files = list[tuple[str, bytes]]


def page_image(number: int, size: tuple[int, int] = PAGE_SIZE, *, noise: bool = False) -> bytes:
    """A PNG that differs for every ``number``. ``noise`` makes it incompressible."""
    if noise:
        data = random.Random(number).randbytes(size[0] * size[1] * 3)
        image = Image.frombytes("RGB", size, data)
    else:
        image = Image.new("RGB", size, ((number * 67) % 256, (number * 131) % 256, 200))
        ImageDraw.Draw(image).text((10, 10), str(number), fill=(0, 0, 0))
    buffer = BytesIO()
    image.save(buffer, "PNG")
    return buffer.getvalue()


def page_name(number: int) -> str:
    # Unpadded, so that only natural order puts page 10 after page 9.
    return f"p{number + 1}.png"


def comic_files(
    pages: int,
    comicinfo: str | None = None,
    size: tuple[int, int] = PAGE_SIZE,
    *,
    noise: bool = False,
) -> Files:
    files = [(page_name(n), page_image(n, size, noise=noise)) for n in reversed(range(pages))]
    if comicinfo is not None:
        files.append(("ComicInfo.xml", comicinfo.encode()))
    return files


def make_cbz(
    path: Path,
    pages: int = 3,
    comicinfo: str | None = None,
    *,
    files: Files | None = None,
    compression: int = zipfile.ZIP_STORED,
    size: tuple[int, int] = PAGE_SIZE,
    noise: bool = False,
) -> Path:
    if files is None:
        files = comic_files(pages, comicinfo, size, noise=noise)
    with zipfile.ZipFile(path, "w", compression) as archive:
        for name, data in files:
            archive.writestr(name, data)
    return path


def make_folder(
    path: Path, pages: int = 3, comicinfo: str | None = None, *, files: Files | None = None
) -> Path:
    path.mkdir()
    for name, data in files or comic_files(pages, comicinfo):
        (path / name).write_bytes(data)
    return path


def make_cb7(
    path: Path,
    pages: int = 3,
    comicinfo: str | None = None,
    *,
    files: Files | None = None,
    filters: list[dict[str, int]] | None = None,
    password: str | None = None,
) -> Path:
    """Solid and compressed, as 7-Zip writes by default."""
    if files is None:
        files = comic_files(pages, comicinfo)
    with py7zr.SevenZipFile(path, "w", filters=filters, password=password) as archive:
        for name, data in files:
            archive.writestr(data, name)
    return path


def sevenzip_number(value: int) -> bytes:
    """A number in a 7z header, in its longest form."""
    return b"\xff" + value.to_bytes(8, "little")


def make_raw_7z(path: Path, next_header: bytes, packed: bytes = b"") -> Path:
    """A 7z written byte by byte, to declare what no archiver would."""
    start = struct.pack("<QQI", len(packed), len(next_header), zlib.crc32(next_header))
    head = b"7z\xbc\xaf\x27\x1c\x00\x04" + struct.pack("<I", zlib.crc32(start)) + start
    path.write_bytes(head + packed + next_header)
    return path


def make_7z_with_packed_header(
    path: Path, method: bytes, packed: bytes, declared: int, properties: bytes = b""
) -> Path:
    """A 7z whose header is compressed with ``method`` and claims to unpack to ``declared``."""
    coder = bytes([len(method) | (0x20 if properties else 0)]) + method
    if properties:
        coder += sevenzip_number(len(properties)) + properties
    pack_info = (
        b"\x06"
        + sevenzip_number(0)
        + sevenzip_number(1)
        + b"\x09"
        + sevenzip_number(len(packed))
        + b"\x00"
    )
    unpack_info = (
        b"\x07\x0b"
        + sevenzip_number(1)
        + b"\x00"
        + sevenzip_number(1)
        + coder
        + b"\x0c"
        + sevenzip_number(declared)
        + b"\x00"
    )
    return make_raw_7z(path, b"\x17" + pack_info + unpack_info + b"\x00", packed)


def make_pdf(
    path: Path,
    pages: int = 3,
    comicinfo: str | None = None,
    *,
    sizes: list[tuple[int, int]] | None = None,
) -> Path:
    """One image per page, sized to render at 200 dpi as it was drawn. PDFs hold no comicinfo."""
    images = [
        Image.open(BytesIO(page_image(n, size)))
        for n, size in enumerate(sizes or [PAGE_SIZE] * pages)
    ]
    images[0].save(path, "PDF", save_all=True, append_images=images[1:], resolution=200)
    return path


# RAR files below are stored, not compressed, because only the proprietary ``rar`` compresses.
# Their headers need RAR 2.9 or later and end with a marker, as current comics do. The compressed,
# solid and Blake2 kinds are committed in tests/data.


@dataclass(frozen=True)
class Copy:
    """A RAR5 entry that refers to an earlier file instead of repeating it."""

    target: str


RarFiles = list[tuple[str, bytes | Copy]]


def _rar4_block(kind: int, flags: int, body: bytes) -> bytes:
    header = struct.pack("<BHH", kind, flags, 7 + len(body)) + body
    return struct.pack("<H", zlib.crc32(header) & 0xFFFF) + header


def _rar4_file(
    name: str,
    data: bytes,
    flags: int = 0,
    *,
    kind: int = 0x74,
    method: int = 0x30,
    version: int = 29,
    crc: int,
) -> bytes:
    raw = name.rstrip("/").encode()
    # Packed size, size, Unix, CRC, DOS time, version needed, method, name length, mode.
    fields = struct.pack(
        "<LLBLLBBHL", len(data), len(data), 3, crc, 0x5A210000, version, method, len(raw), 0o100644
    )
    if name.endswith("/"):
        flags |= 0x00E0
    return _rar4_block(kind, 0x8000 | flags, fields + raw) + data


def make_rar4(
    path: Path,
    pages: int = 3,
    comicinfo: str | None = None,
    *,
    files: RarFiles | None = None,
    corrupt: tuple[str, ...] = (),
    encrypted: str | None = None,
    end_marker: bool = True,
    main_flags: int = 0,
    comment: bool = False,
    version: int = 29,
) -> Path:
    """``encrypted`` is "data" or "names". ``corrupt`` names files whose stored CRC is wrong."""
    if files is None:
        files = list(comic_files(pages, comicinfo))
    if encrypted == "names":
        main_flags |= 0x0080
    out = b"Rar!\x1a\x07\x00" + _rar4_block(0x73, main_flags, bytes(6))
    if comment:
        # A compressed archive comment, which rarfile would unpack with an outside program.
        out += _rar4_file("CMT", bytes(16), kind=0x7A, method=0x33, crc=0)
    for name, data in files:
        assert isinstance(data, bytes), "RAR4 has no file references"
        flags = 0x0004 if encrypted == "data" else 0
        crc = zlib.crc32(data) ^ (name in corrupt)
        out += _rar4_file(name, data, flags, version=version, crc=crc)
    if end_marker:
        out += _rar4_block(0x7B, 0x4000, b"")
    path.write_bytes(out)
    return path


def _vint(number: int) -> bytes:
    out = bytearray()
    while number >= 0x80:
        out.append(number & 0x7F | 0x80)
        number >>= 7
    out.append(number)
    return bytes(out)


def _rar5_block(body: bytes) -> bytes:
    header = _vint(len(body)) + body
    return struct.pack("<L", zlib.crc32(header)) + header


def make_rar5(
    path: Path,
    pages: int = 3,
    comicinfo: str | None = None,
    *,
    files: RarFiles | None = None,
    corrupt: tuple[str, ...] = (),
    encrypted: str | None = None,
    end_marker: bool = True,
) -> Path:
    if files is None:
        files = list(comic_files(pages, comicinfo))
    out = b"Rar!\x1a\x07\x01\x00"
    if encrypted == "names":
        # An encryption header: AES-256, no check value, key rounds and salt.
        out += _rar5_block(_vint(4) + _vint(0) + _vint(0) + _vint(0) + b"\x0f" + bytes(16))
    out += _rar5_block(_vint(1) + _vint(0) + _vint(0))
    sizes: dict[str, int] = {}
    for name, data in files:
        extra = record = b""
        stored = b""
        file_flags = 0
        if isinstance(data, Copy):
            # Redirection record: a copy of another file.
            target = data.target.encode()
            record = _vint(5) + _vint(5) + _vint(0) + _vint(len(target)) + target
            size = sizes[data.target]
        else:
            stored, size = data, len(data)
            sizes[name] = size
            if name.endswith("/"):
                file_flags |= 0x01
            else:
                file_flags |= 0x04
        if encrypted == "data":
            record = _vint(1) + _vint(0) + _vint(0) + b"\x0f" + bytes(32)
        if record:
            extra = _vint(len(record)) + record
        crc = b""
        if file_flags & 0x04:
            crc = struct.pack("<L", zlib.crc32(stored) ^ (name in corrupt))
        raw = name.rstrip("/").encode()
        body = _vint(2) + _vint(0x02 | (0x01 if extra else 0))
        body += _vint(len(extra)) if extra else b""
        body += _vint(len(stored)) + _vint(file_flags) + _vint(size) + _vint(0o100644) + crc
        # Stored, made on Unix, then the name.
        body += _vint(0) + _vint(1) + _vint(len(raw)) + raw + extra
        out += _rar5_block(body) + stored
    if end_marker:
        out += _rar5_block(_vint(5) + _vint(0) + _vint(0))
    path.write_bytes(out)
    return path


def make_zip_with_raw_names(path: Path, files: list[tuple[bytes, bytes]]) -> Path:
    """A ZIP whose names are exactly these bytes, not marked as UTF-8, as older tools write."""
    stand_ins = [f"~{n:02d}~".ljust(len(name), "q") for n, (name, _) in enumerate(files)]
    make_cbz(
        path, files=[(stand_in, data) for stand_in, (_, data) in zip(stand_ins, files, strict=True)]
    )
    content = path.read_bytes()
    for stand_in, (name, _) in zip(stand_ins, files, strict=True):
        assert len(stand_in) == len(name)
        content = content.replace(stand_in.encode(), name)
    path.write_bytes(content)
    return path


def make_blank_pdf(path: Path, width: int, height: int) -> Path:
    """One empty page of ``width`` by ``height`` points."""
    path.write_bytes(
        b"%%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n"
        b"2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
        b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 %d %d]>>endobj\n"
        b"trailer<</Root 1 0 R>>\n%%%%EOF\n" % (width, height)
    )
    return path
