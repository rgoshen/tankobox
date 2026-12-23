"""Reading comics for a scan, a few at a time, off the job handler's thread.

Nothing here touches the database, and nothing but covers is written.
"""

import logging
import threading
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from itertools import islice

from tankobox.application.listing import FORMATS, extension
from tankobox.application.ports.comics import (
    ComicReader,
    MissingToolError,
    NeedsLocalFile,
    OpenComic,
    ParseComicInfo,
    UnreadableComic,
)
from tankobox.application.ports.images import CoverStore, Drawing
from tankobox.domain.comic import ComicFormat
from tankobox.infrastructure.safe_path import PathOutsideRoot
from tankobox.infrastructure.storage import DiskFile, Storage, StorageUnavailable

# These are the scanner's log lines, so they go under its name.
log = logging.getLogger("tankobox.application.scanning")

# How often a scan that is waiting on its readers looks whether to stop.
_CHECK_SECONDS = 0.5
# Comics read at once, and how many more may be waiting for a reader or for the database.
READERS = 4
_IN_FLIGHT = 2 * READERS


@dataclass(frozen=True)
class Read:
    """What a file turned out to hold. ``damaged`` is why it is not a usable comic."""

    file: DiskFile
    format: ComicFormat
    fingerprint: str | None = None
    page_count: int | None = None
    metadata: dict[str, str] = field(default_factory=dict)
    note: str | None = None
    damaged: str | None = None


@dataclass(frozen=True)
class Failed:
    """A file that could not be read for a reason that says nothing about it."""

    file: DiskFile
    reason: str
    # Whether the whole library may have gone.
    check_storage: bool = False


def _comicinfo(comic: ComicReader, parse: ParseComicInfo) -> tuple[dict[str, str], str | None]:
    try:
        xml = comic.comicinfo()
        return ({} if xml is None else parse(xml)), None
    except UnreadableComic as error:
        return {}, f"Its ComicInfo.xml was not used: {error.reason}."


def _cover(
    comic: ComicReader,
    covers: CoverStore,
    drawing: Drawing,
    fingerprint: str,
    path: str,
    stopped: Callable[[], bool],
) -> None:
    try:
        if not covers.path(fingerprint).exists():
            covers.save(fingerprint, drawing.make_cover(comic, stopped))
    except Exception:
        # It is made again when it is first asked for.
        log.warning("a cover could not be made for %s", path, exc_info=True)


def _check_still_there(storage: Storage, disk_path: str) -> None:
    """Raises ``OSError`` if the file can no longer be read at all."""
    source = storage.source(disk_path)
    if source.local_path is not None and source.local_path.is_dir():
        next(source.local_path.iterdir(), None)
        return
    with source.open() as stream:
        stream.read(1)


def system_words(error: OSError) -> str:
    # The rest of the error names server paths.
    return f"It can't be read: {error.strerror or 'unknown error'}."


def _read_comic(
    storage: Storage,
    file: DiskFile,
    covers: CoverStore,
    drawing: Drawing,
    open_comic: OpenComic,
    parse_comicinfo: ParseComicInfo,
    stopped: Callable[[], bool],
) -> Read | Failed:
    by_name = FORMATS.get(extension(file.disk_path), ComicFormat.FOLDER)
    try:
        try:
            with open_comic(storage.source(file.disk_path)) as comic:
                fingerprint = comic.fingerprint()
                metadata, note = _comicinfo(comic, parse_comicinfo)
                _cover(comic, covers, drawing, fingerprint, file.relative_path, stopped)
                return Read(file, comic.format, fingerprint, len(comic.pages), metadata, note)
        except NeedsLocalFile as error:
            return Failed(file, f"Not read: {error.reason}.")
        except UnreadableComic as error:
            # A share that drops can make a good file look cut off.
            _check_still_there(storage, file.disk_path)
            return Read(file, by_name, damaged=f"Not a readable comic: {error.reason}.")
    except PathOutsideRoot:
        return Failed(file, "It leads outside the library.")
    except StorageUnavailable as error:
        return Failed(file, error.reason, check_storage=True)
    except OSError as error:
        return Failed(file, system_words(error), check_storage=True)
    except MissingToolError:
        return Failed(file, "A program Tankobox needs to read it is not installed.")
    except Exception:
        log.exception("a comic could not be read: %s", file.relative_path)
        return Failed(file, "Something went wrong while reading it. The log has the details.")


def read_all(
    storage: Storage,
    files: Sequence[DiskFile],
    covers: CoverStore,
    drawing: Drawing,
    open_comic: OpenComic,
    parse_comicinfo: ParseComicInfo,
    check: Callable[[], None],
) -> Iterator[Read | Failed]:
    """Reads the files, a few at a time. ``check`` raises if the job should not carry on, which
    is asked while nothing finishes too."""
    stopped = threading.Event()
    pool = ThreadPoolExecutor(READERS, thread_name_prefix="scan-read")
    try:
        waiting = iter(files)
        running: set[Future[Read | Failed]] = set()
        while True:
            for file in islice(waiting, _IN_FLIGHT - len(running)):
                running.add(
                    pool.submit(
                        _read_comic,
                        storage,
                        file,
                        covers,
                        drawing,
                        open_comic,
                        parse_comicinfo,
                        stopped.is_set,
                    )
                )
            if not running:
                return
            done, running = wait(running, _CHECK_SECONDS, return_when=FIRST_COMPLETED)
            if not done:
                check()
            for future in done:
                yield future.result()
    finally:
        stopped.set()
        pool.shutdown(cancel_futures=True)
