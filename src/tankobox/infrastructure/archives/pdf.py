"""PDF comics, read through a seekable stream only. Each page is rendered to a JPEG."""

import hashlib
import math
import threading
from io import BytesIO

import pypdfium2  # type: ignore[import-untyped]
from PIL import Image

from tankobox.domain.comic import ComicFormat
from tankobox.infrastructure.archives.base import (
    CHUNK,
    ComicReader,
    Entry,
    GuardedStream,
    Limits,
    UnreadableComic,
)

DPI = 200
# PDF sizes are in points of 1/72 inch.
_SCALE = DPI / 72
# PDFium is not thread-safe, so every call into it, closing included, holds this.
_PDFIUM = threading.RLock()


class PdfReader(ComicReader):
    format = ComicFormat.PDF

    def __init__(self, stream: GuardedStream, limits: Limits) -> None:
        super().__init__(limits, stream)
        # PDFium reads through C callbacks, where an exception would only be printed.
        stream.silent = True
        with self._translated(), _PDFIUM:
            try:
                self._document = pypdfium2.PdfDocument(stream)
            except pypdfium2.PdfiumError as error:
                if error.err_code == pypdfium2.raw.FPDF_ERR_PASSWORD:
                    raise UnreadableComic("it is password protected") from error
                raise
            try:
                count = len(self._document)
                self._check_count(count)
                self._set_entries(
                    [Entry(f"page-{n + 1:04d}.jpg", None, None, n) for n in range(count)]
                )
                # Here, so that a failed read also closes the document under the lock.
                stream.raise_failure()
            except BaseException:
                self._document.close()
                raise

    def _read(self, entry: Entry, limit: int) -> bytes:
        image = self._render(entry)
        buffer = BytesIO()
        image.save(buffer, "JPEG", quality=90)
        return self._join([buffer.getvalue()], limit)

    def _render(self, entry: Entry) -> Image.Image:
        assert isinstance(entry.key, int)
        with _PDFIUM:
            page = self._document[entry.key]
            try:
                width, height = page.get_size()
                pixels = math.ceil(width * _SCALE) * math.ceil(height * _SCALE)
                if not (width > 0 and height > 0 and pixels <= self.limits.max_pixels):
                    raise UnreadableComic("a page is too large to draw")
                bitmap = page.render(scale=_SCALE)
                try:
                    image: Image.Image = bitmap.to_pil().convert("RGB")
                    return image
                finally:
                    bitmap.close()
            finally:
                page.close()

    def fingerprint(self) -> str:
        """``v1:`` and a SHA-256 of the file, as rendered pages change with the PDFium version."""
        self._check_open()
        assert self._stream is not None
        digest = hashlib.sha256()
        with self._translated():
            self._stream.seek(0)
            while chunk := self._stream.read(CHUNK):
                digest.update(chunk)
        return f"v1:{digest.hexdigest()}"

    def close(self) -> None:
        with _PDFIUM:
            self._document.close()
        super().close()
