"""Covers and page images.

A comic's images are untrusted and a small file can hold a huge one, so only page formats are
opened, nothing over the limits is decoded, and large ones are decoded one at a time.

``ImageService`` serves them in the web process. It unpacks a comic once into ``PageCache``,
which is keyed by fingerprint and never by comic id, as SQLite gives ids out again. Covers
that are missing are made by the worker, in ``make_missing_cover``.
"""

import asyncio
import errno
import json
import logging
import os
import tempfile
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import nullcontext
from dataclasses import asdict, dataclass
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image, ImageFile, ImageOps
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from tankobox.application.jobs import JobContext, JobQueue, Lane
from tankobox.application.libraries import queue_scan
from tankobox.config import Settings
from tankobox.domain.comic import ComicFormat, FileStatus, LibraryStatus
from tankobox.infrastructure.archives import (
    ComicReader,
    Limits,
    MissingToolError,
    UnreadableComic,
    open_comic,
)
from tankobox.infrastructure.db import write_transaction
from tankobox.infrastructure.page_cache import PageCache
from tankobox.infrastructure.safe_path import PathOutsideRoot
from tankobox.infrastructure.storage import Storage, StorageStatus, storage_for
from tankobox.infrastructure.tables import Comic, Library

log = logging.getLogger(__name__)

COVER_SIZE = (300, 450)
_QUALITY = 80
# The most that is decoded for a cover, far below what a page may be: several readers can be
# at work, and each pixel costs a number of bytes while it is drawn.
COVER_MAX_PIXELS = 40_000_000
# Above this an image is decoded only while no other large one is.
_LARGE_PIXELS = 16_000_000
_large = threading.Lock()
# Named, so that Pillow never tries one of its other parsers, some of which run programs.
_FORMATS = ("JPEG", "PNG", "WEBP", "GIF", "AVIF", "BMP")
_TRANSPARENT = ("RGBA", "RGBa", "LA", "La", "PA")

# Pillow's own guard against huge images, set to ours: below it, it would warn about pages
# that are allowed.
Image.MAX_IMAGE_PIXELS = Limits().max_pixels


def make_cover(reader: ComicReader) -> bytes:
    """The first page as a WebP within ``COVER_SIZE``, never cropped or enlarged."""
    data = reader.read_page(0)
    with Image.open(BytesIO(data), formats=_FORMATS) as image:
        pixels = image.width * image.height
        if pixels > reader.limits.max_pixels:
            raise UnreadableComic("the cover is too large to draw")
        with _large if pixels > _LARGE_PIXELS else nullcontext():
            cover = _draw(image)
    buffer = BytesIO()
    cover.save(buffer, "WEBP", quality=_QUALITY)
    return buffer.getvalue()


def _draw(image: ImageFile.ImageFile) -> Image.Image:
    # Square, as it may yet be turned.
    square = (max(COVER_SIZE), max(COVER_SIZE))
    # A JPEG can be decoded smaller from the start, which changes its size.
    image.draft(None, square)
    if image.width * image.height > COVER_MAX_PIXELS:
        raise UnreadableComic("the cover is too large to draw")
    # Shrunk before it is converted or turned, each of which makes another copy.
    small = _resizable(image)
    small.thumbnail(square)
    cover = _flatten(ImageOps.exif_transpose(small))
    cover.thumbnail(COVER_SIZE)
    return cover


def _resizable(image: Image.Image) -> Image.Image:
    """``image``, converted first only if resizing it as it is would spoil it."""
    if image.mode == "P":
        return image.convert("RGBA" if "transparency" in image.info else "RGB")
    if image.mode == "1":
        return image.convert("L")
    if image.mode.startswith("I;16"):
        return image.convert("I")
    if "transparency" in image.info:
        # One colour stands for transparent, and resizing would blend it away.
        return image.convert("RGBA")
    return image


def _flatten(image: Image.Image) -> Image.Image:
    """``image`` in RGB, with anything transparent on white."""
    if image.mode == "I":
        # Converting straight to 8 bits would clip nearly everything to white.
        return image.convert("I").point(lambda value: value * (1 / 256)).convert("RGB")
    if image.mode in _TRANSPARENT or "transparency" in image.info:
        rgba = image.convert("RGBA")
        paper = Image.new("RGB", rgba.size, "white")
        paper.paste(rgba, mask=rgba.getchannel("A"))
        return paper
    return image.convert("RGB")


def cover_path(config_dir: Path, fingerprint: str) -> Path:
    """Where the cover of comics with this fingerprint is kept."""
    version, _, digest = fingerprint.partition(":")
    return config_dir / "thumbnails" / digest[:2] / f"{version}-{digest}.webp"


def save_cover(config_dir: Path, fingerprint: str, webp: bytes) -> Path:
    """Writes the cover in one step, so that it is never seen half written."""
    path = cover_path(config_dir, fingerprint)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    part = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as file:
            file.write(webp)
        part.replace(path)
    finally:
        part.unlink(missing_ok=True)
    return path


# Pages

CACHE_BYTES = 2 * 1024**3
UNPACKS_AT_ONCE = 2
# Images decoded or resized at once. The large ones also take turns.
_DRAWING_AT_ONCE = min(4, os.cpu_count() or 1)
# A page of more pixels than this is served as it is rather than resized here.
MAX_RESIZE_PIXELS = 100_000_000
_PAGE_QUALITY = 90
# The most a WebP can be on a side.
_WEBP_SIDE = 16383
# Cover jobs waiting to be run. Older ones are dropped, as scrolling has left them behind.
MAX_QUEUED_COVERS = 100
# How long a page that could not be read is not tried again.
_BAD_PAGE_SECONDS = 300.0
# How long a cover that failed through no fault of the comic is not tried again.
_RETRY_COVER_SECONDS = 60.0
# The comics whose page sizes, or troubles, are remembered.
_REMEMBERED = 200
_SIZES = "sizes.json"

_MEDIA_TYPES = {
    "JPEG": "image/jpeg",
    # A JPEG with more pictures after the first, which browsers show as a JPEG.
    "MPO": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp",
    "GIF": "image/gif",
    "AVIF": "image/avif",
}
_ORIENTATION = 0x0112
_TURNS = {
    2: Image.Transpose.FLIP_LEFT_RIGHT,
    3: Image.Transpose.ROTATE_180,
    4: Image.Transpose.FLIP_TOP_BOTTOM,
    5: Image.Transpose.TRANSPOSE,
    6: Image.Transpose.ROTATE_270,
    7: Image.Transpose.TRANSVERSE,
    8: Image.Transpose.ROTATE_90,
}
# The orientations that swap width and height.
_SIDEWAYS = (5, 6, 7, 8)

# Made once, so that nothing has to draw text with a font while running.
PLACEHOLDER = (Path(__file__).with_name("placeholder.webp")).read_bytes()
PLACEHOLDER_SIZE = (800, 1200)


class ImageError(Exception):
    """An image that can't be given. ``code`` is for the web app to translate."""

    status = 500
    code = "failed"
    detail = "Something went wrong. The log has the details."

    def __init__(self) -> None:
        super().__init__(self.detail)


class ComicNotFoundError(ImageError):
    status, code, detail = 404, "comic_not_found", "There is no such comic."


class ComicMissingError(ImageError):
    status, code, detail = 404, "comic_missing", "This comic's file is missing."


class PageNotFoundError(ImageError):
    status, code, detail = 404, "page_not_found", "There is no such page."


class ComicUnreadableError(ImageError):
    status, code, detail = 422, "comic_unreadable", "This comic's file can't be read."


class FileChangedError(ImageError):
    status, code = 409, "file_changed"
    detail = "This comic's file has changed. It is being scanned again."


class OutsideLibraryError(ImageError):
    status, code = 409, "outside_library"
    detail = "This comic's file is not inside its library. Scan the library again."


class LibraryOfflineError(ImageError):
    status, code, detail = 503, "library_offline", "This comic's library is offline."


class FileUnavailableError(ImageError):
    status, code, detail = 503, "file_unavailable", "This comic's file can't be opened."


class ToolMissingError(ImageError):
    status, code = 503, "tool_missing"
    detail = "A program Tankobox needs to read this comic is not installed."


class DiskFullError(ImageError):
    status, code, detail = 507, "disk_full", "The disk holding Tankobox's settings is full."


class ShuttingDownError(ImageError):
    status, code, detail = 503, "shutting_down", "Tankobox is shutting down."


# The failures of a cover job that are reported for a while and then tried again.
_PASSING = {
    error.code: error
    for error in (
        FileChangedError,
        OutsideLibraryError,
        LibraryOfflineError,
        FileUnavailableError,
        ToolMissingError,
        DiskFullError,
    )
}


@dataclass(frozen=True)
class ComicRef:
    """What is known of a comic when its images are asked for."""

    id: int
    library_id: int
    disk_path: str
    fingerprint: str | None
    page_count: int
    size: int
    mtime_ns: int
    status: FileStatus
    offline: bool
    storage: Storage

    @property
    def key(self) -> str:
        """The name of its folder in the cache."""
        assert self.fingerprint is not None
        return self.fingerprint.replace(":", "-")

    @property
    def stamp(self) -> tuple[int, int]:
        """Changes when the file is another one, even if its index is the same."""
        return self.size, self.mtime_ns


def find_comic(
    sessions: sessionmaker[Session], libraries_dir: Path, comic_id: int
) -> ComicRef | None:
    with sessions() as session:
        comic = session.get(Comic, comic_id)
        if comic is None:
            return None
        library = session.get_one(Library, comic.library_id)
        return ComicRef(
            id=comic.id,
            library_id=library.id,
            disk_path=comic.disk_path,
            fingerprint=comic.fingerprint,
            page_count=comic.page_count or 0,
            size=comic.size,
            mtime_ns=comic.mtime_ns,
            status=comic.file_status,
            offline=library.status is LibraryStatus.OFFLINE,
            storage=storage_for(library, libraries_dir),
        )


@dataclass(frozen=True)
class Served:
    data: bytes
    media_type: str
    # Set when this is the placeholder rather than the page or cover.
    broken: bool = False


_BROKEN = Served(PLACEHOLDER, "image/webp", broken=True)


@dataclass(frozen=True)
class PageSize:
    index: int
    width: int
    height: int


@dataclass(frozen=True)
class PageImage:
    """What an image's header says. The size is as shown, after its EXIF orientation."""

    format: str
    width: int
    height: int
    orientation: int
    animated: bool


def probe(data: bytes) -> PageImage | None:
    """Reads the header only. None if it is not an image that can be shown."""
    try:
        with Image.open(BytesIO(data), formats=_FORMATS) as image:
            orientation = 1
            # Asking a PNG that has none in its header would decode the whole image.
            if image.format != "PNG" or "exif" in image.info:
                orientation = image.getexif().get(_ORIENTATION, 1)
            width, height = image.size
            if orientation in _SIDEWAYS:
                width, height = height, width
            # The further pictures in an MPO are not frames of an animation.
            animated = bool(getattr(image, "is_animated", False)) and image.format != "MPO"
            assert image.format is not None
            return PageImage(image.format, width, height, orientation, animated)
    except Exception:
        return None


def _encode(image: Image.Image, format: str, **options: Any) -> bytes:
    buffer = BytesIO()
    image.save(buffer, format, **options)
    return buffer.getvalue()


def resize(data: bytes, info: PageImage, width: int) -> bytes | None:
    """The image as a JPEG ``width`` wide, which must be narrower than it is.

    Lanczos keeps line art and screen tones sharper than the other filters, and shrinks in one
    pass with ``reducing_gap``, whose first cheap step is not visible. Colour keeps its full
    resolution (no chroma subsampling), so that coloured lines don't bleed. JPEG encodes many
    times faster than WebP and has no size limit a page can reach.

    None if the image is too large to decode here.
    """
    size = (width, max(1, round(info.height * width / info.width)))
    # As stored, which is turned only after it has shrunk.
    stored = size[::-1] if info.orientation in _SIDEWAYS else size
    with Image.open(BytesIO(data), formats=_FORMATS) as image:
        image.draft(None, stored)
        pixels = image.width * image.height
        if pixels > MAX_RESIZE_PIXELS:
            return None
        with _large if pixels > _LARGE_PIXELS else nullcontext():
            profile = image.info.get("icc_profile") if image.mode in ("RGB", "L") else None
            small = _resizable(image).resize(stored, Image.Resampling.LANCZOS, reducing_gap=3.0)
            if info.orientation in _TURNS:
                small = small.transpose(_TURNS[info.orientation])
            if small.mode != "L":
                small = _flatten(small)
    return _encode(small, "JPEG", quality=_PAGE_QUALITY, subsampling=0, icc_profile=profile)


def _converted(data: bytes) -> Served:
    """A format browsers may not show, losslessly in one they do."""
    with (
        Image.open(BytesIO(data), formats=_FORMATS) as image,
        _large if image.width * image.height > _LARGE_PIXELS else nullcontext(),
    ):
        image.load()
        if max(image.size) > _WEBP_SIDE:
            return Served(_encode(image, "PNG"), "image/png")
        return Served(_encode(image, "WEBP", lossless=True), "image/webp")


class _Unpack:
    """One run over a comic, shared by everyone waiting for its pages. ``only`` is one page."""

    def __init__(self, ref: ComicRef, only: int | None) -> None:
        self.ref = ref
        self.only = only
        # The pages dealt with, and who waits for those still to come.
        self.passed: set[int] = set()
        self.waiting: dict[int, Future[bytes | None]] = {}
        self.sizes: Future[tuple[list[PageSize], bool]] = Future()


class ImageService:
    """Serves covers and pages. Asynchronous methods never block the event loop."""

    def __init__(
        self,
        sessions: sessionmaker[Session],
        settings: Settings,
        queue: JobQueue,
        cache_bytes: int = CACHE_BYTES,
    ) -> None:
        self._sessions = sessions
        self._settings = settings
        self._queue = queue
        self.limits = Limits()
        self.cache = PageCache(settings.config_dir / "cache" / "pages", cache_bytes)
        # Guards everything below, and the state of each unpack.
        self._lock = threading.Lock()
        self._closed = False
        self._unpacks: dict[tuple[int, str, int | None], _Unpack] = {}
        # Comics the cache could not hold, which are read a page at a time from then on.
        self._too_big: set[str] = set()
        # Pages that could not be read, with the file they were in and when to try again.
        self._bad: OrderedDict[tuple[str, int], tuple[tuple[int, int], float]] = OrderedDict()
        self._sizes: OrderedDict[str, tuple[list[PageSize], bool, float]] = OrderedDict()
        self._unpackers = ThreadPoolExecutor(UNPACKS_AT_ONCE, thread_name_prefix="unpack")
        self._drawers = ThreadPoolExecutor(_DRAWING_AT_ONCE, thread_name_prefix="image")

    @property
    def closed(self) -> bool:
        return self._closed

    def close(self) -> None:
        """Stops unpacking after the page in hand, and waits for the threads to end."""
        with self._lock:
            self._closed = True
        self._unpackers.shutdown(cancel_futures=True)
        self._drawers.shutdown()
        with self._lock:
            unstarted, self._unpacks = list(self._unpacks.values()), {}
        for unpack in unstarted:
            self._fail(unpack, ShuttingDownError())

    async def find(self, comic_id: int) -> ComicRef:
        ref = await asyncio.to_thread(
            find_comic, self._sessions, self._settings.libraries_dir, comic_id
        )
        if ref is None:
            raise ComicNotFoundError
        return ref

    @staticmethod
    def check_readable(ref: ComicRef) -> None:
        """Raises unless the comic has pages to serve."""
        if ref.status is FileStatus.MISSING:
            raise ComicMissingError
        if ref.status is FileStatus.UNREADABLE or ref.fingerprint is None:
            raise ComicUnreadableError

    async def _draw[T](self, work: Callable[[], T]) -> T:
        if self._closed:
            raise ShuttingDownError
        return await asyncio.get_running_loop().run_in_executor(self._drawers, work)

    async def page(self, ref: ComicRef, index: int, width: int | None) -> Served:
        """The page, no wider than ``width``, or the placeholder if it can't be shown."""
        self.check_readable(ref)
        if index >= ref.page_count:
            raise PageNotFoundError
        if width is not None:
            name = f"{index}-{width}"
            if (made := await asyncio.to_thread(self.cache.get, ref.key, name)) is not None:
                return Served(made, "image/jpeg")
        original = await self._original(ref, index)
        if original is None:
            return _BROKEN
        return await self._draw(lambda: self._shape(ref, index, width, original))

    def _shape(self, ref: ComicRef, index: int, width: int | None, original: bytes) -> Served:
        info = probe(original)
        if info is None or info.width * info.height > self.limits.max_pixels:
            return _BROKEN
        try:
            # Animations are left whole, as resizing would keep only the first frame.
            if width is not None and width < info.width and not info.animated:
                made = resize(original, info, width)
                if made is not None:
                    self.cache.put(ref.key, f"{index}-{width}", made)
                    return Served(made, "image/jpeg")
            if info.format == "BMP":
                return self._converted(ref, index, original)
        except Exception:
            log.info("page %d of comic %d can't be drawn", index, ref.id, exc_info=True)
            return _BROKEN
        return Served(original, _MEDIA_TYPES[info.format])

    def _converted(self, ref: ComicRef, index: int, original: bytes) -> Served:
        name = f"{index}-web"
        if (made := self.cache.get(ref.key, name)) is not None:
            kind = probe(made)
            assert kind is not None
            return Served(made, _MEDIA_TYPES[kind.format])
        served = _converted(original)
        self.cache.put(ref.key, name, served.data)
        return served

    async def _original(self, ref: ComicRef, index: int) -> bytes | None:
        """The page as it is in the comic, or None if it can't be read."""
        name = str(index)
        # A few times over, as the file may be removed between being found and being read.
        for _ in range(3):
            data = await asyncio.to_thread(self.cache.get, ref.key, name)
            if data is not None:
                return data
            waiting = self._want(ref, index)
            if waiting is not None:
                # Shielded: a request that gives up must not cancel what others wait for.
                return await asyncio.shield(asyncio.wrap_future(waiting))
        raise FileUnavailableError

    def _want(self, ref: ComicRef, index: int) -> Future[bytes | None] | None:
        """What will give the page. None if it is in the cache after all."""
        name = str(index)
        with self._lock:
            if self._closed:
                raise ShuttingDownError
            assert ref.fingerprint is not None
            unpack = self._unpacks.get((ref.id, ref.fingerprint, None))
            if unpack is None or index in unpack.passed:
                if self.cache.has(ref.key, name):
                    return None
                if self._is_bad(ref, index):
                    bad: Future[bytes | None] = Future()
                    bad.set_result(None)
                    return bad
                # One page only, if the cache can't hold the comic or has lost this page.
                alone = unpack is not None or ref.fingerprint in self._too_big
                unpack = self._unpack_for(ref, index if alone else None)
            return unpack.waiting.setdefault(index, Future())

    def _unpack_for(self, ref: ComicRef, only: int | None) -> _Unpack:
        """The unpack under way, or a new one. The lock is held."""
        assert ref.fingerprint is not None
        key = (ref.id, ref.fingerprint, only)
        unpack = self._unpacks.get(key)
        if unpack is None:
            unpack = self._unpacks[key] = _Unpack(ref, only)
            self._unpackers.submit(self._run, key, unpack)
        return unpack

    def _is_bad(self, ref: ComicRef, index: int) -> bool:
        assert ref.fingerprint is not None
        found = self._bad.get((ref.fingerprint, index))
        return found is not None and found[0] == ref.stamp and found[1] > time.monotonic()

    def _run(self, key: tuple[int, str, int | None], unpack: _Unpack) -> None:
        error: Exception
        try:
            self._unpack(unpack)
            error = FileUnavailableError()
        except ImageError as known:
            error = known
        except Exception as unknown:
            log.exception("comic %d could not be unpacked", unpack.ref.id)
            error = unknown
        with self._lock:
            self._unpacks.pop(key, None)
        # For whoever is still waiting. After a good run that is no one.
        self._fail(unpack, error)

    def _fail(self, unpack: _Unpack, error: Exception) -> None:
        with self._lock:
            waiting, unpack.waiting = list(unpack.waiting.values()), {}
        for future in waiting:
            future.set_exception(error)
        if not unpack.sizes.done():
            unpack.sizes.set_exception(error)

    def _unpack(self, unpack: _Unpack) -> None:
        ref = unpack.ref
        assert ref.fingerprint is not None
        sizes: dict[int, PageSize] = {}
        complete = True
        with self.cache.pinned(ref.key):
            try:
                source = ref.storage.source(ref.disk_path)
                before = _file_stamp(source.local_path)
                with open_comic(source, self.limits) as comic:
                    if comic.fingerprint() != ref.fingerprint:
                        self._changed(ref)
                    for index, data in self._read(comic, unpack):
                        if self._closed:
                            raise ShuttingDownError
                        if _file_stamp(source.local_path) != before:
                            self.cache.discard(ref.key)
                            self._changed(ref)
                        info = None if data is None else probe(data)
                        if info is None or info.width * info.height > self.limits.max_pixels:
                            complete = False
                            sizes[index] = PageSize(index, *PLACEHOLDER_SIZE)
                        else:
                            sizes[index] = PageSize(index, info.width, info.height)
                        self._give(unpack, index, data)
            except PathOutsideRoot as error:
                raise OutsideLibraryError from error
            except MissingToolError as error:
                raise ToolMissingError from error
            except UnreadableComic as error:
                # A share that drops can make a good file look cut off.
                try:
                    _check_still_there(ref.storage, ref.disk_path)
                except OSError as gone:
                    raise _storage_error(ref, gone) from gone
                # Most likely a new file that is still being copied.
                if _is_replaced(ref):
                    self._changed(ref)
                raise ComicUnreadableError from error
            except OSError as error:
                raise _storage_error(ref, error) from error
            if unpack.only is None:
                self._keep_sizes(ref, [sizes[index] for index in sorted(sizes)], complete)
                unpack.sizes.set_result(
                    ([sizes[index] for index in sorted(sizes)], complete),
                )

    def _read(self, comic: ComicReader, unpack: _Unpack) -> Iterator[tuple[int, bytes | None]]:
        """The pages to deal with. Where any page is as cheap to reach as the next, those
        asked for come first. A RAR or 7Z is read in one pass, which may be solid."""
        if unpack.only is not None:
            yield unpack.only, _page(comic, unpack.only)
            return
        if comic.format not in (ComicFormat.CBZ, ComicFormat.PDF, ComicFormat.FOLDER):
            yield from comic.read_pages()
            return
        left = dict.fromkeys(range(len(comic.pages)))
        total = 0
        while left:
            with self._lock:
                index = next((i for i in unpack.waiting if i in left), next(iter(left)))
            del left[index]
            data = _page(comic, index)
            total += len(data or b"")
            if total > comic.limits.max_unpacked_bytes:
                raise ComicUnreadableError
            yield index, data

    def _give(self, unpack: _Unpack, index: int, data: bytes | None) -> None:
        """Stores a page and hands it to whoever waits for it."""
        ref = unpack.ref
        assert ref.fingerprint is not None
        stored = data is not None and self.cache.put(ref.key, str(index), data)
        with self._lock:
            if data is None:
                expires = time.monotonic() + _BAD_PAGE_SECONDS
                _remember(self._bad, (ref.fingerprint, index), (ref.stamp, expires))
            elif not stored:
                self._too_big.add(ref.fingerprint)
            unpack.passed.add(index)
            waiting = unpack.waiting.pop(index, None)
        if waiting is not None:
            waiting.set_result(data)

    def _changed(self, ref: ComicRef) -> None:
        """Never serve what is there now as the comic that was scanned."""
        with write_transaction(self._sessions) as session:
            queue_scan(self._queue, session, ref.library_id)
        raise FileChangedError

    def _keep_sizes(self, ref: ComicRef, sizes: list[PageSize], complete: bool) -> None:
        assert ref.fingerprint is not None
        # A list with a placeholder in it may change, so it is not written down.
        if complete:
            text = json.dumps([asdict(size) for size in sizes])
            self.cache.put(ref.key, _SIZES, text.encode())
        with self._lock:
            expires = time.monotonic() + _BAD_PAGE_SECONDS
            _remember(self._sizes, ref.fingerprint, (sizes, complete, expires))

    async def page_sizes(self, ref: ComicRef) -> tuple[list[PageSize], bool]:
        """Every page's size as shown, and whether all of them can be shown."""
        self.check_readable(ref)
        assert ref.fingerprint is not None
        stored = await asyncio.to_thread(self.cache.get, ref.key, _SIZES)
        if stored is not None:
            return [PageSize(**size) for size in json.loads(stored)], True
        with self._lock:
            if self._closed:
                raise ShuttingDownError
            known = self._sizes.get(ref.fingerprint)
            if known is not None and known[2] > time.monotonic():
                return known[0], known[1]
            waiting = self._unpack_for(ref, None).sizes
        return await asyncio.shield(asyncio.wrap_future(waiting))

    # Covers

    def cover(self, ref: ComicRef) -> Served | None:
        """The cover, or None once a job has been queued to make it. Blocks."""
        config_dir = self._settings.config_dir
        if ref.fingerprint is not None:
            try:
                return Served(cover_path(config_dir, ref.fingerprint).read_bytes(), "image/webp")
            except FileNotFoundError:
                pass
        if ref.status is FileStatus.MISSING:
            raise ComicMissingError
        if ref.status is FileStatus.UNREADABLE or ref.fingerprint is None:
            return _BROKEN
        failure = _read_failure(config_dir, ref)
        if failure is not None:
            code, at = failure
            if code == ComicUnreadableError.code:
                return _BROKEN
            if time.time() - at < _RETRY_COVER_SECONDS:
                raise _PASSING.get(code, FileUnavailableError)()
        if ref.offline:
            raise LibraryOfflineError
        try:
            self._queue.enqueue(
                "cover",
                {"comic_id": ref.id, "fingerprint": ref.fingerprint},
                Lane.INTERACTIVE,
                f"cover:{ref.fingerprint}",
                keep_newest=MAX_QUEUED_COVERS,
            )
        except OperationalError as error:
            if "full" in str(error.orig):
                raise DiskFullError from error
            raise
        return None


def _page(comic: ComicReader, index: int) -> bytes | None:
    try:
        return comic.read_page(index)
    except UnreadableComic:
        return None


def _remember[K, V](memory: OrderedDict[K, V], key: K, value: V) -> None:
    memory[key] = value
    memory.move_to_end(key)
    while len(memory) > _REMEMBERED:
        memory.popitem(last=False)


def _file_stamp(path: Path | None) -> tuple[int, int] | None:
    if path is None:
        return None
    status = path.stat()
    return status.st_size, status.st_mtime_ns


def _is_replaced(ref: ComicRef) -> bool:
    """Whether the file is not the one that was scanned. Unknown, and so False, for folders."""
    path = ref.storage.source(ref.disk_path).local_path
    return path is not None and path.is_file() and _file_stamp(path) != ref.stamp


def _check_still_there(storage: Storage, disk_path: str) -> None:
    """Raises ``OSError`` if the file can no longer be read at all."""
    source = storage.source(disk_path)
    if source.local_path is not None and source.local_path.is_dir():
        next(source.local_path.iterdir(), None)
        return
    with source.open() as stream:
        stream.read(1)


def _storage_error(ref: ComicRef, error: OSError) -> ImageError:
    if error.errno == errno.ENOSPC:
        return DiskFullError()
    if ref.offline or ref.storage.check() is not StorageStatus.OK:
        return LibraryOfflineError()
    return FileUnavailableError()


# Covers that are missing, made by the worker


def _failure_path(config_dir: Path, fingerprint: str) -> Path:
    return cover_path(config_dir, fingerprint).with_suffix(".failed")


def _read_failure(config_dir: Path, ref: ComicRef) -> tuple[str, float] | None:
    """Why the cover could not be made from this very file, and when."""
    assert ref.fingerprint is not None
    try:
        note = json.loads(_failure_path(config_dir, ref.fingerprint).read_bytes())
        if (note["size"], note["mtime_ns"]) != ref.stamp:
            return None
        return str(note["code"]), float(note["at"])
    except OSError, ValueError, KeyError, TypeError:
        return None


def _note_failure(config_dir: Path, ref: ComicRef, code: str) -> None:
    assert ref.fingerprint is not None
    path = _failure_path(config_dir, ref.fingerprint)
    note = {"size": ref.size, "mtime_ns": ref.mtime_ns, "code": code, "at": time.time()}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(note))
    except OSError:
        log.warning("a failed cover could not be noted", exc_info=True)


def make_missing_cover(
    ctx: JobContext,
    payload: dict[str, Any],
    *,
    sessions: sessionmaker[Session],
    settings: Settings,
) -> None:
    """The ``cover`` job. Does nothing if the comic is gone or is no longer that file."""
    ref = find_comic(sessions, settings.libraries_dir, payload["comic_id"])
    fingerprint = payload["fingerprint"]
    if ref is None or ref.fingerprint != fingerprint or ref.status is not FileStatus.PRESENT:
        return
    if cover_path(settings.config_dir, fingerprint).exists():
        return
    failure: ImageError
    try:
        try:
            with open_comic(ref.storage.source(ref.disk_path)) as comic:
                if comic.fingerprint() != fingerprint:
                    with write_transaction(sessions) as session:
                        queue_scan(JobQueue(sessions), session, ref.library_id)
                    failure = FileChangedError()
                else:
                    save_cover(settings.config_dir, fingerprint, make_cover(comic))
                    return
        except UnreadableComic:
            _check_still_there(ref.storage, ref.disk_path)
            failure = ComicUnreadableError()
    except PathOutsideRoot:
        failure = OutsideLibraryError()
    except MissingToolError:
        failure = ToolMissingError()
    except OSError as error:
        # Pillow raises ``OSError`` with no error number for a damaged image.
        failure = ComicUnreadableError() if error.errno is None else _storage_error(ref, error)
    except Exception:
        log.info("comic %d has no drawable cover", ref.id, exc_info=True)
        failure = ComicUnreadableError()
    _note_failure(settings.config_dir, ref, failure.code)
    ctx.item_failed(ref.disk_path, failure.detail)
