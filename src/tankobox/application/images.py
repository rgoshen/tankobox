"""Serving covers and pages.

``ImageService`` serves them in the web process. It unpacks a comic once into ``PageCache``,
which is keyed by fingerprint and never by comic id, as a comic's file can be replaced by
another. Covers that are missing are made by the worker, in ``cover_job``.
"""

import asyncio
import json
import logging
import os
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path

from tankobox.application.comic_files import (
    ComicRef,
    check_still_there,
    find_comic,
    storage_error,
)
from tankobox.application.cover_job import read_failure
from tankobox.application.image_errors import (
    PASSING,
    ComicMissingError,
    ComicNotFoundError,
    ComicUnreadableError,
    CoverFailedError,
    DiskFullError,
    FileChangedError,
    FileGoneError,
    FileUnavailableError,
    ImageError,
    LibraryOfflineError,
    OutsideLibraryError,
    PageNotFoundError,
    ShuttingDownError,
    ToolMissingError,
)
from tankobox.application.jobs import JobQueue, Lane
from tankobox.application.libraries import queue_scan
from tankobox.application.ports.comics import (
    AbortedError,
    ComicReader,
    Limits,
    MissingToolError,
    OpenComic,
    UnpackTimeoutError,
    UnreadableComic,
)
from tankobox.application.ports.images import (
    CoverStore,
    Drawing,
    ImageRepositories,
    JxlDecoder,
    PageCache,
    Put,
)
from tankobox.application.ports.storage import PathOutsideRoot, Storages
from tankobox.application.ports.unit_of_work import DatabaseFull, UnitOfWork
from tankobox.application.scanning import is_parked
from tankobox.domain import image_rules
from tankobox.domain.comic import ComicFormat, FileStatus
from tankobox.domain.image_rules import CONVERTED, MEDIA_TYPES, PageImage, Served, showable

log = logging.getLogger(__name__)


CACHE_BYTES = 2 * 1024**3
UNPACKS_AT_ONCE = 2
# Images decoded or resized at once. The large ones have a thread of their own, so that those
# waiting their turn leave the others free.
_DRAWING_AT_ONCE = min(4, os.cpu_count() or 1)
# Cover jobs waiting to be run. Older ones are dropped, as scrolling has left them behind.
MAX_QUEUED_COVERS = 100
# How long a page that could not be read is not tried again.
_BAD_PAGE_SECONDS = 300.0
# The comics whose page sizes, or troubles, are remembered.
_REMEMBERED = 200
_SIZES = "sizes.json"

# Made once, so that nothing has to draw text with a font while running.
PLACEHOLDER = (Path(__file__).with_name("placeholder.webp")).read_bytes()
PLACEHOLDER_SIZE = (800, 1200)
_BROKEN = Served(PLACEHOLDER, "image/webp", broken=True)


@dataclass(frozen=True)
class PageSize:
    index: int
    width: int
    height: int


class _Unpack:
    """One run over a comic, shared by everyone waiting for its pages. ``only`` is one page."""

    def __init__(self, ref: ComicRef, only: int | None) -> None:
        self.ref = ref
        self.only = only
        # The pages dealt with, and who waits for those still to come.
        self.passed: set[int] = set()
        self.waiting: dict[int, Future[bytes | None]] = {}
        self.sizes: Future[tuple[list[PageSize], bool]] = Future()
        # How many requests are waiting on it now, and whether a thread has taken it up.
        self.listeners = 0
        self.started = False


class _GaveWayError(Exception):
    """An unpack that nobody waited for stopped, to let one that somebody does run."""


class ImageService:
    """Serves covers and pages. Asynchronous methods never block the event loop."""

    def __init__(
        self,
        uow: UnitOfWork[ImageRepositories],
        queue: JobQueue,
        *,
        cache: PageCache,
        covers: CoverStore,
        drawing: Drawing,
        jxl: JxlDecoder,
        open_comic: OpenComic,
        storages: Storages,
    ) -> None:
        """``cache`` is this process's alone, and ``close`` stops ``jxl`` for good."""
        self._uow = uow
        self._queue = queue
        self._covers = covers
        self._drawing = drawing
        self._open_comic = open_comic
        self._storages = storages
        self.limits = Limits()
        self.cache = cache
        # Guards everything below, and the state of each unpack.
        self._lock = threading.Lock()
        self._closed = False
        self._unpacks: dict[tuple[int, str, int | None], _Unpack] = {}
        # Comics the cache could not hold, which are read a page at a time from then on.
        self._too_big: set[str] = set()
        # Pages that could not be read, by comic, with the file they were in and when to try
        # again.
        self._bad: OrderedDict[str, dict[int, tuple[tuple[int, int], float]]] = OrderedDict()
        self._sizes: OrderedDict[str, tuple[list[PageSize], bool, float]] = OrderedDict()
        self._unpackers = ThreadPoolExecutor(UNPACKS_AT_ONCE, thread_name_prefix="unpack")
        self._drawers = ThreadPoolExecutor(_DRAWING_AT_ONCE, thread_name_prefix="image")
        self._large_drawer = ThreadPoolExecutor(1, thread_name_prefix="image-large")
        # The comics open for unpacking, to be stopped when closing.
        self._readers: set[ComicReader] = set()
        self._jxl = jxl

    @property
    def closed(self) -> bool:
        return self._closed

    def close(self) -> None:
        """Stops unpacking and waits for the threads to end. Safe to call again."""
        with self._lock:
            self._closed = True
            readers = list(self._readers)
        for reader in readers:
            reader.abort()
        self._jxl.abort()
        self._unpackers.shutdown(cancel_futures=True)
        self._drawers.shutdown()
        self._large_drawer.shutdown()
        with self._lock:
            unstarted, self._unpacks = list(self._unpacks.values()), {}
        for unpack in unstarted:
            self._fail(unpack, ShuttingDownError())

    async def find(self, comic_id: int) -> ComicRef:
        ref = await asyncio.to_thread(find_comic, self._uow, self._storages, comic_id)
        if ref is None:
            raise ComicNotFoundError
        return ref

    @staticmethod
    def check_readable(ref: ComicRef) -> None:
        """Raises unless the comic has pages to serve."""
        if ref.status is FileStatus.MISSING:
            raise ComicMissingError
        if is_parked(ref.id, ref.disk_path):
            # A move displaced it: its record waits under a path no file can have,
            # until the question on the library's card is answered.
            raise FileGoneError
        if ref.status is FileStatus.UNREADABLE or ref.fingerprint is None:
            raise ComicUnreadableError

    async def _draw[T](self, work: Callable[[], T], *, large: bool = False) -> T:
        if self._closed:
            raise ShuttingDownError
        drawers = self._large_drawer if large else self._drawers
        try:
            return await asyncio.get_running_loop().run_in_executor(drawers, work)
        except AbortedError as error:
            raise ShuttingDownError from error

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
        info = await self._draw(lambda: self._drawing.probe(original))
        if info is None or not showable(info, self.limits.max_pixels):
            return _BROKEN
        # Animations are left whole, as resizing would keep only the first frame.
        resizing = width is not None and width < info.width and not info.animated
        if not resizing:
            if info.format not in CONVERTED:
                return Served(original, MEDIA_TYPES[info.format])
            name = f"{index}-web"
            if (made := await asyncio.to_thread(self.cache.get, ref.key, name)) is not None:
                return await self._draw(lambda: _as_served(made, self._drawing))
        return await self._draw(
            lambda: self._shape(ref, index, width if resizing else None, original, info),
            # A JPEG XL may wait its turn to be decoded, which must not hold up other pages.
            large=info.format == "JXL" or info.width * info.height > image_rules.LARGE_PIXELS,
        )

    def _shape(
        self, ref: ComicRef, index: int, width: int | None, original: bytes, info: PageImage
    ) -> Served:
        try:
            if info.format == "JXL":
                return self._shape_jxl(ref, index, width, original)
            if width is not None and (made := self._resized(ref, index, width, original, info)):
                return made
            if info.format == "BMP":
                return self._converted(ref, index, original)
        except AbortedError:
            raise
        except Exception:
            log.info("page %d of comic %d can't be drawn", index, ref.id, exc_info=True)
            return _BROKEN
        return Served(original, MEDIA_TYPES[info.format])

    def _shape_jxl(self, ref: ComicRef, index: int, width: int | None, original: bytes) -> Served:
        """Decoded to PNG first, which is then treated as any page is."""
        png = self._jxl.to_png(original, image_rules.MAX_CONVERT_PIXELS)
        info = self._drawing.probe(png)
        if info is None:
            return _BROKEN
        if width is not None and (made := self._resized(ref, index, width, png, info)):
            return made
        return self._converted(ref, index, png)

    def _resized(
        self, ref: ComicRef, index: int, width: int, data: bytes, info: PageImage
    ) -> Served | None:
        made = self._drawing.resize(data, info, width)
        if made is None:
            return None
        self.cache.put(ref.key, f"{index}-{width}", made)
        return Served(made, "image/jpeg")

    def _converted(self, ref: ComicRef, index: int, original: bytes) -> Served:
        served = self._drawing.convert(original)
        self.cache.put(ref.key, f"{index}-web", served.data)
        return served

    async def _original(self, ref: ComicRef, index: int) -> bytes | None:
        """The page as it is in the comic, or None if it can't be read."""
        name = str(index)
        # A few times over, as the file may be removed between being found and being read.
        for _ in range(3):
            data = await asyncio.to_thread(self.cache.get, ref.key, name)
            if data is not None:
                return data
            wanted = self._want(ref, index)
            if wanted is not None:
                return await self._listen(*wanted)
        raise FileUnavailableError

    async def _listen[T](self, unpack: _Unpack | None, waiting: Future[T]) -> T:
        """Waits, counted among the unpack's listeners, which ``_want`` or the like added to."""
        try:
            # Shielded: a request that gives up must not cancel what others wait for.
            return await asyncio.shield(asyncio.wrap_future(waiting))
        finally:
            if unpack is not None:
                with self._lock:
                    unpack.listeners -= 1

    def _want(
        self, ref: ComicRef, index: int
    ) -> tuple[_Unpack | None, Future[bytes | None]] | None:
        """What will give the page, and from which unpack. None if it is in the cache after
        all."""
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
                    return None, bad
                # One page only, if the cache can't hold the comic, is failing to, or has lost
                # this page.
                alone = unpack is not None or ref.fingerprint in self._too_big or self.cache.failing
                unpack = self._unpack_for(ref, index if alone else None)
            unpack.listeners += 1
            return unpack, unpack.waiting.setdefault(index, Future())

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
        found = self._bad.get(ref.fingerprint, {}).get(index)
        return found is not None and found[0] == ref.stamp and found[1] > time.monotonic()

    def _run(self, key: tuple[int, str, int | None], unpack: _Unpack) -> None:
        error: Exception
        with self._lock:
            unpack.started = True
        try:
            if self._give_way(unpack):
                return
            self._unpack(unpack)
            error = FileUnavailableError()
        except _GaveWayError:
            return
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

    def _give_way(self, unpack: _Unpack) -> bool:
        """Drops the unpack if nobody waits for it, and one that somebody does wait for has no
        thread to run on. Its pages so far stay in the cache."""
        assert unpack.ref.fingerprint is not None
        with self._lock:
            if unpack.listeners or self._closed:
                return False
            others = self._unpacks.values()
            if sum(other.started for other in others) < UNPACKS_AT_ONCE:
                return False
            if not any(other.listeners and not other.started for other in others):
                return False
            del self._unpacks[(unpack.ref.id, unpack.ref.fingerprint, unpack.only)]
            return True

    @contextmanager
    def _reading(self, comic: ComicReader) -> Iterator[None]:
        """Lets ``close`` stop the reader."""
        with self._lock:
            if self._closed:
                raise ShuttingDownError
            self._readers.add(comic)
        try:
            yield
        finally:
            with self._lock:
                self._readers.discard(comic)

    def _unpack(self, unpack: _Unpack) -> None:
        ref = unpack.ref
        assert ref.fingerprint is not None
        sizes: dict[int, PageSize] = {}
        complete = True
        with self.cache.pinned(ref.key):
            try:
                source = ref.storage.source(ref.disk_path)
                before = _file_stamp(source.local_path)
                with self._open_comic(source, self.limits) as comic, self._reading(comic):
                    if comic.fingerprint() != ref.fingerprint:
                        self._changed(ref)
                    for index, data in self._read(comic, unpack):
                        if self._closed:
                            raise ShuttingDownError
                        # An edit in place may leave a folder's size and time as they were.
                        replaced = data is not None and not comic.unchanged(index, data)
                        if replaced or _file_stamp(source.local_path) != before:
                            self._changed(ref)
                        info = None if data is None else self._drawing.probe(data)
                        if info is None or not showable(info, self.limits.max_pixels):
                            complete = False
                            sizes[index] = PageSize(index, *PLACEHOLDER_SIZE)
                        else:
                            sizes[index] = PageSize(index, info.width, info.height)
                        self._give(unpack, index, data)
                        if self._give_way(unpack):
                            raise _GaveWayError
            except AbortedError as error:
                raise ShuttingDownError from error
            except PathOutsideRoot as error:
                raise OutsideLibraryError from error
            except MissingToolError as error:
                raise ToolMissingError from error
            except UnpackTimeoutError as error:
                raise FileUnavailableError from error
            except UnreadableComic as error:
                # A share that drops can make a good file look cut off.
                try:
                    check_still_there(ref.storage, ref.disk_path)
                except OSError as gone:
                    raise storage_error(ref, gone) from gone
                # Most likely a new file that is still being copied.
                if _is_replaced(ref):
                    self._changed(ref)
                raise ComicUnreadableError from error
            except OSError as error:
                raise storage_error(ref, error) from error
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
        stored = None if data is None else self.cache.put(ref.key, str(index), data)
        with self._lock:
            if data is None:
                expires = time.monotonic() + _BAD_PAGE_SECONDS
                pages = self._bad.get(ref.fingerprint, {})
                pages[index] = (ref.stamp, expires)
                _remember(self._bad, ref.fingerprint, pages)
            elif stored is Put.NO_ROOM:
                self._too_big.add(ref.fingerprint)
            unpack.passed.add(index)
            waiting = unpack.waiting.pop(index, None)
        if waiting is not None:
            waiting.set_result(data)

    def _changed(self, ref: ComicRef) -> None:
        """Never serve what is there now as the comic that was scanned, nor, once that is known,
        what was kept of the comic before: a next request is to find the change too."""
        assert ref.fingerprint is not None
        self.cache.discard(ref.key)
        with self._lock:
            self._sizes.pop(ref.fingerprint, None)
        try:
            with self._uow.write() as repos:
                queue_scan(self._queue, repos, ref.library_id)
        except DatabaseFull as error:
            raise DiskFullError from error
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
            unpack = self._unpack_for(ref, None)
            unpack.listeners += 1
        return await self._listen(unpack, unpack.sizes)

    # Covers

    def cover(self, ref: ComicRef) -> Served | None:
        """The cover, or None once a job has been queued to make it. Blocks."""
        if ref.fingerprint is not None:
            made = self._covers.read(ref.fingerprint)
            if made is not None:
                return Served(made, "image/webp")
        if ref.status is FileStatus.MISSING:
            raise ComicMissingError
        if is_parked(ref.id, ref.disk_path):
            raise FileGoneError
        if ref.status is FileStatus.UNREADABLE or ref.fingerprint is None:
            return _BROKEN
        code = read_failure(self._covers, self._drawing.decoder, ref)
        if code == ComicUnreadableError.code:
            return _BROKEN
        if code is not None:
            raise PASSING.get(code, FileUnavailableError)()
        if ref.offline:
            raise LibraryOfflineError
        # A job could not save it, nor note that, so one would be queued for every request.
        if not self._covers.can_save(ref.fingerprint):
            raise CoverFailedError
        try:
            self._queue.enqueue(
                "cover",
                {"comic_id": ref.id, "fingerprint": ref.fingerprint},
                Lane.INTERACTIVE,
                f"cover:{ref.fingerprint}",
                keep_newest=MAX_QUEUED_COVERS,
            )
        except DatabaseFull as error:
            raise DiskFullError from error
        return None


def _as_served(converted: bytes, drawing: Drawing) -> Served:
    info = drawing.probe(converted)
    assert info is not None
    return Served(converted, MEDIA_TYPES[info.format])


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
