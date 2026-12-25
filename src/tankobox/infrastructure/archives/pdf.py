"""PDF comics, read through a seekable stream only. Each page is rendered to a JPEG."""

import hashlib
import math
import threading
from io import BytesIO

import pypdfium2  # type: ignore[import-untyped]

from tankobox.application.ports.comics import Limits, UnreadableComic
from tankobox.domain.comic import ComicFormat
from tankobox.infrastructure.archives.base import CHUNK, ArchiveReader, Entry, GuardedStream

DPI = 200
# A page of more pixels than this at 200 dpi is drawn smaller, to bound the memory: about 200 MB.
# A 22 by 17 inch spread is 15 million, and a 10 by 100 inch strip 40 million.
MAX_DRAWN_PIXELS = 50_000_000
# The most a JPEG can hold on a side is 65,500. One less, since PDFium rounds sizes up.
MAX_SIDE = 65_499
# PDF sizes are in points of 1/72 inch.
_SCALE = DPI / 72
# PDFium is not thread-safe, so every call into it, closing included, holds this.
_PDFIUM = threading.RLock()


class PdfReader(ArchiveReader):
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
        return self._join([self._render(entry)], limit)

    def _render(self, entry: Entry) -> bytes:
        """The page as a JPEG."""
        assert isinstance(entry.key, int)
        with _PDFIUM:
            page = self._document[entry.key]
            try:
                width, height = page.get_size()
                if not (width > 0 and height > 0):
                    raise UnreadableComic("a page has no size")
                scale = min(
                    _SCALE,
                    math.sqrt(MAX_DRAWN_PIXELS / (width * height)),
                    MAX_SIDE / max(width, height),
                )
                if math.ceil(width * scale) * math.ceil(height * scale) > self.limits.max_pixels:
                    raise UnreadableComic("a page is too large to draw")
                # RGB with a spare byte is what Pillow can use where it is, without a copy.
                bitmap = page.render(scale=scale, rev_byteorder=True, prefer_bgrx=True)
                try:
                    buffer = BytesIO()
                    bitmap.to_pil().save(buffer, "JPEG", quality=90)
                    return buffer.getvalue()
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
