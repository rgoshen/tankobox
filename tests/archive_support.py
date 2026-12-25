"""Helpers shared by the archive tests."""

import errno
import io
import os
import shutil
from io import BytesIO
from pathlib import Path
from typing import BinaryIO

import pytest

from factories import (
    make_cb7,
    make_cbz,
    make_folder,
    make_pdf,
    make_rar4,
    make_rar5,
)
from tankobox.application.ports.comics import ComicSource, Limits
from tankobox.infrastructure.archives import open_comic

MAKERS = [make_cbz, make_cb7, make_pdf, make_folder, make_rar4, make_rar5]


RAR_MAKERS = [make_rar4, make_rar5]


DATA = Path(__file__).parent / "data"


SMALL = Limits(max_entries=20, max_unpacked_bytes=2_000_000, max_page_bytes=1_000_000)


def fingerprint(source: Path | ComicSource) -> str:
    with open_comic(source) as comic:
        return comic.fingerprint()


def require_unar() -> None:
    if shutil.which("unar") is None:
        if os.environ.get("CI"):
            pytest.fail("unar is not installed, and RAR tests must run in CI")
        pytest.skip("unar is not installed; install it to run the RAR tests")


class CountingStream(io.RawIOBase):
    def __init__(self, path: Path, source: CountingSource) -> None:
        super().__init__()
        self._file = path.open("rb", buffering=0)
        self._source = source

    def read(self, size: int = -1) -> bytes:
        data = self._file.read(size) or b""
        self._source.bytes_read += len(data)
        return data

    def seek(self, offset: int, whence: int = 0) -> int:
        return self._file.seek(offset, whence)

    def tell(self) -> int:
        return self._file.tell()

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def close(self) -> None:
        self._file.close()
        super().close()


class CountingSource:
    """A comic with no local path, as in the cloud, that counts what is read from it."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.size = path.stat().st_size
        self.bytes_read = 0
        self.streams: list[BinaryIO] = []
        self.source = ComicSource(path.name, self._open, None)

    def _open(self) -> BinaryIO:
        stream = CountingStream(self.path, self)
        self.streams.append(stream)  # type: ignore[arg-type]
        return stream  # type: ignore[return-value]


def set_zip_field(path: Path, local: int, central: int, value: bytes) -> Path:
    """Overwrite a header field of every entry, at its offset in each kind of header."""
    data = bytearray(path.read_bytes())
    for signature, offset in ((b"PK\x03\x04", local), (b"PK\x01\x02", central)):
        start = data.find(signature)
        while start != -1:
            data[start + offset : start + offset + len(value)] = value
            start = data.find(signature, start + 4)
    path.write_bytes(data)
    return path


class FailingStream(BytesIO):
    """A share that drops out after ``allowed`` reads."""

    def __init__(self, data: bytes, allowed: int) -> None:
        super().__init__(data)
        self.allowed = allowed

    def read(self, size: int | None = -1) -> bytes:
        if self.allowed == 0:
            raise OSError(errno.EIO, "I/O error")
        self.allowed -= 1
        return super().read(size)


def require_djxl() -> None:
    if shutil.which("djxl") is None or shutil.which("jxlinfo") is None:
        if os.environ.get("CI"):
            pytest.fail("djxl and jxlinfo are not installed, and JPEG XL tests must run in CI")
        pytest.skip("djxl is not installed; install libjxl to run the JPEG XL tests")
