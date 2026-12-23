"""Scanning a library: bringing the database up to date with the files in it.

A wrong answer here makes comics look lost, or gives one comic's progress to another. So a
library that may not be all there changes nothing, comics are followed by fingerprint rather
than by name, and marking comics missing is the last thing done, in one transaction.

A comic whose file another comic now has keeps its record under a path no file can have
(``_no_file``), until it is marked missing or found again.

The job can stop anywhere and be run again. What it writes before the last step is only what
it would write however the rest turns out.
"""

import logging
import threading
import time
from collections import defaultdict
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from contextlib import AbstractContextManager, closing
from dataclasses import dataclass, field
from itertools import islice
from pathlib import Path
from typing import Any

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session, sessionmaker

from tankobox.application.catalog import Documents
from tankobox.application.jobs import JobContext, JobQueue
from tankobox.application.libraries import queue_scan
from tankobox.application.listing import FORMATS, extension, find_comics, nfc
from tankobox.config import Settings
from tankobox.domain.comic import ComicFormat, FileStatus, LibraryStatus, LibraryType, Source
from tankobox.domain.filename import parse_filename
from tankobox.domain.merge import FieldValue, merge_scan
from tankobox.domain.scan_plan import KnownComic, match_moves, may_be_marked, plan_scan
from tankobox.domain.search import Document, real_path, sort_keys
from tankobox.infrastructure.archives import (
    ComicReader,
    MissingToolError,
    NeedsLocalFile,
    UnreadableComic,
    open_comic,
)
from tankobox.infrastructure.comicinfo import parse_comicinfo
from tankobox.infrastructure.db import write_transaction
from tankobox.infrastructure.image_drawing import cover_path, make_cover, save_cover
from tankobox.infrastructure.safe_path import PathOutsideRoot
from tankobox.infrastructure.storage import (
    DiskFile,
    Skipped,
    Storage,
    StorageStatus,
    StorageUnavailable,
    storage_for,
)
from tankobox.infrastructure.tables import Comic, ComicField, Library, ReadingProgress
from tankobox.infrastructure.unit_of_work import SqliteRepositories

log = logging.getLogger(__name__)

# Comics written at a time, so that they appear while the scan runs.
BATCH = 50
# How often a scan that is waiting on its readers looks whether to stop.
_CHECK_SECONDS = 0.5
# Comics read at once, and how many more may be waiting for a reader or for the database.
READERS = 4
_IN_FLIGHT = 2 * READERS
# Rows to a query, well under SQLite's limit on parameters.
_CHUNK = 500

_EMPTY = "No comics were found where there were some before. Is the folder still mounted?"
_GONE = "The library stopped being readable during the scan."
_LATER = (
    "It looks like a comic that could not be read just now. It will be looked at again on the"
    " next scan."
)


def _reachable(storage: Storage, expect_files: bool) -> bool:
    """Whether the library is still there: listable, and not empty if it had files."""
    try:
        if storage.check() is not StorageStatus.OK:
            return False
        if not expect_files:
            return True
        walk = storage.walk(lambda item: None)
        # Only the first is asked for, and closing lets go of the folders.
        with closing(walk):  # type: ignore[type-var]
            return next(walk, None) is not None
    except OSError:
        return False


# Reading, which happens off the handler's thread and writes nothing but covers


@dataclass(frozen=True)
class _Read:
    """What a file turned out to hold. ``damaged`` is why it is not a usable comic."""

    file: DiskFile
    format: ComicFormat
    fingerprint: str | None = None
    page_count: int | None = None
    metadata: dict[str, str] = field(default_factory=dict)
    note: str | None = None
    damaged: str | None = None


@dataclass(frozen=True)
class _Failed:
    """A file that could not be read for a reason that says nothing about it."""

    file: DiskFile
    reason: str
    # Whether the whole library may have gone.
    check_storage: bool = False


def _comicinfo(comic: ComicReader) -> tuple[dict[str, str], str | None]:
    try:
        xml = comic.comicinfo()
        return ({} if xml is None else parse_comicinfo(xml)), None
    except UnreadableComic as error:
        return {}, f"Its ComicInfo.xml was not used: {error.reason}."


def _cover(
    comic: ComicReader,
    config_dir: Path,
    fingerprint: str,
    path: str,
    stopped: Callable[[], bool],
) -> None:
    try:
        if not cover_path(config_dir, fingerprint).exists():
            save_cover(config_dir, fingerprint, make_cover(comic, stopped))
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


def _system_words(error: OSError) -> str:
    # The rest of the error names server paths.
    return f"It can't be read: {error.strerror or 'unknown error'}."


def _read_comic(
    storage: Storage, file: DiskFile, config_dir: Path, stopped: Callable[[], bool]
) -> _Read | _Failed:
    by_name = FORMATS.get(extension(file.disk_path), ComicFormat.FOLDER)
    try:
        try:
            with open_comic(storage.source(file.disk_path)) as comic:
                fingerprint = comic.fingerprint()
                metadata, note = _comicinfo(comic)
                _cover(comic, config_dir, fingerprint, file.relative_path, stopped)
                return _Read(file, comic.format, fingerprint, len(comic.pages), metadata, note)
        except NeedsLocalFile as error:
            return _Failed(file, f"Not read: {error.reason}.")
        except UnreadableComic as error:
            # A share that drops can make a good file look cut off.
            _check_still_there(storage, file.disk_path)
            return _Read(file, by_name, damaged=f"Not a readable comic: {error.reason}.")
    except PathOutsideRoot:
        return _Failed(file, "It leads outside the library.")
    except StorageUnavailable as error:
        return _Failed(file, error.reason, check_storage=True)
    except OSError as error:
        return _Failed(file, _system_words(error), check_storage=True)
    except MissingToolError:
        return _Failed(file, "A program Tankobox needs to read it is not installed.")
    except Exception:
        log.exception("a comic could not be read: %s", file.relative_path)
        return _Failed(file, "Something went wrong while reading it. The log has the details.")


def _read_all(
    storage: Storage, files: Sequence[DiskFile], config_dir: Path, check: Callable[[], None]
) -> Iterator[_Read | _Failed]:
    """Reads the files, a few at a time. ``check`` raises if the job should not carry on, which
    is asked while nothing finishes too."""
    stopped = threading.Event()
    pool = ThreadPoolExecutor(READERS, thread_name_prefix="scan-read")
    try:
        waiting = iter(files)
        running: set[Future[_Read | _Failed]] = set()
        while True:
            for file in islice(waiting, _IN_FLIGHT - len(running)):
                running.add(pool.submit(_read_comic, storage, file, config_dir, stopped.is_set))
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


# Writing


@dataclass(frozen=True)
class _Known:
    comic: KnownComic
    fingerprint: str | None
    filename_type: LibraryType | None


def _no_file(comic_id: int, relative_path: str) -> str:
    """A path for a comic whose own has gone to another. No file can have it."""
    return f"/{comic_id}/{real_path(relative_path)}"


def _merged(
    rows: list[ComicField],
    metadata: dict[str, str],
    library_type: LibraryType,
    path: str,
    *,
    stale: bool,
) -> dict[str, FieldValue]:
    """The fields a comic at ``path`` is to have. ``stale`` if its name or type has changed."""
    stored = {r.name: FieldValue(r.value, r.source, r.locked) for r in rows}
    # What the old name or the old type gave no longer holds.
    if stale:
        stored = {n: v for n, v in stored.items() if v.locked or v.source is not Source.FILENAME}
    return merge_scan(stored, metadata, parse_filename(real_path(path), library_type)).fields


def _values(fields: dict[str, FieldValue]) -> dict[str, str]:
    return {name: field.value for name, field in fields.items()}


def _merge_fields(
    session: Session,
    comic: Comic,
    rows: list[ComicField],
    metadata: dict[str, str],
    library_type: LibraryType,
    documents: Documents,
    *,
    renamed: bool,
) -> Document:
    """Brings a comic's fields up to date with what its file and name now say.

    Returns what is to be indexed for it.
    """
    by_name = {row.name: row for row in rows}
    stale = renamed or comic.filename_type != library_type
    merged = _merged(rows, metadata, library_type, comic.relative_path, stale=stale)
    for field_name, row in by_name.items():
        if field_name not in merged:
            session.delete(row)
    for field_name, value in merged.items():
        kept = by_name.get(field_name)
        if kept is None:
            kept = ComicField(comic_id=comic.id, name=field_name)
            session.add(kept)
        kept.value, kept.source, kept.locked = value.value, value.source, value.locked
    comic.filename_type = library_type
    values = _values(merged)
    comic.series_sort, comic.volume_sort, comic.number_sort, comic.title_sort = sort_keys(
        values, comic.relative_path
    )
    return documents.of(values, comic.relative_path)


def _fields_of(session: Session, ids: Sequence[int]) -> dict[int, list[ComicField]]:
    fields: defaultdict[int, list[ComicField]] = defaultdict(list)
    for start in range(0, len(ids), _CHUNK):
        query = select(ComicField).where(ComicField.comic_id.in_(ids[start : start + _CHUNK]))
        for row in session.scalars(query):
            fields[row.comic_id].append(row)
    return fields


def _comics_of(session: Session, ids: Sequence[int]) -> dict[int, Comic]:
    comics: dict[int, Comic] = {}
    for start in range(0, len(ids), _CHUNK):
        query = select(Comic).where(Comic.id.in_(ids[start : start + _CHUNK]))
        comics |= {comic.id: comic for comic in session.scalars(query)}
    return comics


def _set_content(comic: Comic, read: _Read) -> None:
    comic.relative_path = read.file.relative_path
    comic.disk_path = read.file.disk_path
    comic.format = read.format
    comic.size = read.file.size
    comic.mtime_ns = read.file.mtime_ns
    comic.page_count = read.page_count
    comic.fingerprint = read.fingerprint
    comic.file_status = FileStatus.PRESENT if read.damaged is None else FileStatus.UNREADABLE
    comic.status_reason = read.damaged


def _store(
    session: Session,
    library: Library,
    items: Sequence[tuple[int | None, _Read]],
    documents: Documents,
) -> None:
    """Writes what was read to the comic with the id, or to a new comic where there is none."""
    ids = [comic_id for comic_id, _ in items if comic_id is not None]
    comics = _comics_of(session, ids)
    fields = _fields_of(session, ids)
    changed: dict[int, Document] = {}
    for comic_id, read in items:
        comic = None if comic_id is None else comics.get(comic_id)
        renamed = False
        if comic is None:
            comic = Comic(library_id=library.id)
            _set_content(comic, read)
            session.add(comic)
            session.flush()
        elif read.damaged is not None and comic.fingerprint is not None:
            # It was a good comic once: everything about it is kept.
            comic.disk_path = read.file.disk_path
            comic.size, comic.mtime_ns = read.file.size, read.file.mtime_ns
            comic.file_status, comic.status_reason = FileStatus.UNREADABLE, read.damaged
            continue
        else:
            renamed = comic.relative_path != read.file.relative_path
            _set_content(comic, read)
        changed[comic.id] = _merge_fields(
            session,
            comic,
            fields.get(comic.id, []),
            read.metadata,
            library.type,
            documents,
            renamed=renamed,
        )
    SqliteRepositories(session).search_index.write(changed)


class _OfflineError(Exception):
    """The library is not all there, so nothing more may change."""


class _Scan:
    def __init__(
        self,
        ctx: JobContext,
        sessions: sessionmaker[Session],
        config_dir: Path,
        storage: Storage,
        library_id: int,
    ) -> None:
        self.ctx = ctx
        self.sessions = sessions
        self.config_dir = config_dir
        self.storage = storage
        self.library_id = library_id
        self.known: dict[str, _Known] = {}
        # Read results that wait for all the others: possible moves, and comics gone bad.
        self.held: dict[str, _Read] = {}
        self.damaged: list[tuple[int, _Read]] = []
        self.batch: list[tuple[int | None, _Read]] = []
        # The size and modified time of each file whose content is not known this time, and of
        # each the last time. And what the comics at those paths are thought to hold.
        self.unread: dict[str, list[int]] = {}
        self.unread_before: dict[str, list[int]] = {}
        self.thought: dict[str, str] = {}
        self.candidates: set[str] = set()
        self.found_any = False
        self._seen_at = 0.0
        # Raises once the root is not the folder that was listed. Set by ``run``.
        self._same_root: Callable[[], None] = lambda: None
        # Text folded before the last step's lock, for the move step. Nothing else is kept, or a
        # first scan would hold the text of the whole library until it ends.
        self.documents = Documents()

    def write(self) -> AbstractContextManager[Session]:
        return write_transaction(self.sessions)

    def library(self, session: Session) -> Library:
        """The library, in a write transaction, once it is sure the job should still write."""
        # Removing a library cancels its jobs, so this comes first.
        self.ctx.raise_if_cancelled_in(SqliteRepositories(session))
        library = session.get(Library, self.library_id)
        assert library is not None
        return library

    def run(self) -> None:
        try:
            with self.storage.hold_root() as same_root:
                self._same_root = same_root
                self._run()
        except StorageUnavailable as error:
            raise _OfflineError(error.reason) from error

    def _run(self) -> None:
        skipped: list[Skipped] = []
        try:
            found = list(find_comics(self.storage, skipped.append))
        except OSError as error:
            raise _OfflineError(
                error.reason if isinstance(error, StorageUnavailable) else _system_words(error)
            ) from error
        self.found_any = bool(found)
        everything = self._load()
        with self.sessions() as session:
            row = session.get(Library, self.library_id)
            self.unread_before = {} if row is None else row.unread_files
        unlisted = self._unlisted(everything, found, skipped)
        considered = [k for k in everything if k.comic.id not in unlisted]
        self.known = {k.comic.relative_path: k for k in considered}
        plan = plan_scan([k.comic for k in considered], found, root_ok=True)
        if plan.offline:
            raise _OfflineError(_EMPTY)
        for item in skipped:
            self.ctx.item_failed(nfc(item.path), item.reason)
        self._tidy(found, plan.to_read)

        listed = {file.relative_path for file in found}
        to_read = {file.relative_path for file in plan.to_read}
        self.candidates = {
            k.fingerprint
            for k in considered
            if k.fingerprint is not None
            and (k.comic.relative_path not in listed or k.comic.relative_path in to_read)
        }
        self._read(plan.to_read)
        self._finish(considered, plan.vanished, listed)

    def _load(self) -> list[_Known]:
        query = select(
            Comic.id,
            Comic.relative_path,
            Comic.disk_path,
            Comic.size,
            Comic.mtime_ns,
            Comic.file_status,
            Comic.fingerprint,
            Comic.filename_type,
        ).where(Comic.library_id == self.library_id)
        with self.sessions() as session:
            return [_Known(KnownComic(*row[:6]), *row[6:]) for row in session.execute(query)]

    def _unlisted(
        self, everything: list[_Known], found: list[DiskFile], skipped: list[Skipped]
    ) -> set[int]:
        """Comics that may well be there, but that the listing could not show."""
        if not skipped:
            return set()
        listed = {file.relative_path for file in found}
        paths = {nfc(item.path) for item in skipped}
        folders = tuple(f"{path}/" for path in paths)
        return {
            k.comic.id
            for k in everything
            if k.comic.relative_path not in listed
            and (k.comic.relative_path in paths or k.comic.relative_path.startswith(folders))
        }

    def _tidy(self, found: list[DiskFile], to_read: list[DiskFile]) -> None:
        """What can be brought up to date without opening a file."""
        unread = {file.relative_path for file in to_read}
        renamed = [
            {"id": k.comic.id, "disk_path": file.disk_path}
            for file in found
            if file.relative_path not in unread
            and (k := self.known[file.relative_path]).comic.disk_path != file.disk_path
        ]
        with self.write() as session:
            library = self.library(session)
            library.status = LibraryStatus.ONLINE
            if renamed:
                session.execute(update(Comic), renamed)
            library_type = library.type
        self._rederive(library_type)

    def _rederive(self, library_type: LibraryType) -> None:
        """Reads names again for comics whose values were worked out for another library type."""
        # Those about to be read too: a damaged one keeps its values whatever the read gives.
        query = select(Comic.id).where(
            Comic.library_id == self.library_id,
            or_(Comic.filename_type.is_(None), Comic.filename_type != library_type),
        )
        with self.sessions() as session:
            stale = list(session.scalars(query))
        for start in range(0, len(stale), _CHUNK):
            ids = stale[start : start + _CHUNK]
            with self.write() as session:
                self.library(session)
                fields = _fields_of(session, ids)
                changed = {
                    comic.id: _merge_fields(
                        session,
                        comic,
                        fields.get(comic.id, []),
                        {},
                        library_type,
                        Documents(),
                        renamed=False,
                    )
                    for comic in _comics_of(session, ids).values()
                }
                SqliteRepositories(session).search_index.write(changed)

    def _read(self, files: list[DiskFile]) -> None:
        total = len(files)
        with closing(
            _read_all(self.storage, files, self.config_dir, self.ctx.raise_if_cancelled)
        ) as results:  # type: ignore[type-var]
            for done, result in enumerate(results, 1):
                self._sort(result)
                if len(self.batch) >= BATCH:
                    self._write_batch()
                self.ctx.progress(done, total, "Reading comics")
                self.ctx.raise_if_cancelled()
        self._write_batch()

    def _check_storage(self) -> None:
        # Not for every file: with many unreadable ones that is a lot of listing. The last
        # step looks again in any case.
        if time.monotonic() - self._seen_at < 1:
            return
        self._same_root()
        if not _reachable(self.storage, expect_files=True):
            raise _OfflineError(_GONE)
        self._seen_at = time.monotonic()

    def _sort(self, result: _Read | _Failed) -> None:
        """Decides whether what was read can be written now or must wait."""
        path = result.file.relative_path
        known = self.known.get(path)
        fingerprint = None if known is None else known.fingerprint
        comic_id = None if known is None else known.comic.id
        if isinstance(result, _Failed) or result.damaged is not None:
            self.unread[path] = [result.file.size, result.file.mtime_ns]
        if isinstance(result, _Failed):
            if result.check_storage:
                self._check_storage()
            self.ctx.item_failed(path, result.reason)
            if fingerprint is not None:
                self.thought[path] = fingerprint
            return
        if result.note is not None:
            self.ctx.item_failed(path, result.note)
        if result.damaged is not None:
            self.ctx.item_failed(path, result.damaged)
            if fingerprint is None:
                self.batch.append((comic_id, result))
            else:
                # A comic that was good once. It may have moved, so this waits for the rest.
                assert comic_id is not None
                self.damaged.append((comic_id, result))
            return
        assert result.fingerprint is not None
        if fingerprint == result.fingerprint or (
            fingerprint is None and result.fingerprint not in self.candidates
        ):
            self.batch.append((comic_id, result))
        else:
            self.held[path] = result

    def _write_batch(self) -> None:
        if not self.batch:
            return
        # What was read is not written if it may be from another folder than the one listed.
        self._same_root()
        with self.write() as session:
            _store(session, self.library(session), self.batch, Documents())
        self.batch = []

    def _finish(self, considered: list[_Known], vanished: list[int], listed: set[str]) -> None:
        """Moves, then comics that are gone, all in one transaction."""
        # A file that was already like this the last time is not waited for any longer.
        fresh = {path for path, seen in self.unread.items() if self.unread_before.get(path) != seen}
        self._defer(fresh)
        total = sum(k.comic.status is not FileStatus.MISSING for k in considered)
        self._prepare(considered)
        self._check_before_finishing(may_be_missing=bool(vanished) or bool(self.held))
        with self.write() as session:
            library = self.library(session)
            gone = self._apply_moves(session, library, considered, set(vanished), listed)
            approved = set(library.approved_ids)
            marked = may_be_marked(total, set(gone), set(library.waiting_ids), approved)
            asked = [comic_id for comic_id in gone if comic_id not in marked]
            if fresh:
                marked -= self._still_wanted(considered) - approved
            for start in range(0, len(gone), _CHUNK):
                session.execute(
                    update(Comic)
                    .where(Comic.id.in_([i for i in gone[start : start + _CHUNK] if i in marked]))
                    .values(file_status=FileStatus.MISSING, status_reason=None)
                )
            library.waiting_ids, library.pending_missing = asked, len(asked)
            library.approved_ids = []
            library.unread_files = self.unread

    def _prepare(self, considered: list[_Known]) -> None:
        """Folds what the held comics will be searched by, before the write lock is taken.

        It guesses which record each will go to. A wrong guess only means that text is folded
        again under the lock.
        """
        by_fingerprint: defaultdict[str | None, list[int]] = defaultdict(list)
        for k in considered:
            by_fingerprint[k.fingerprint].append(k.comic.id)
        targets: dict[str, int | None] = {}
        for path, read in self.held.items():
            same = by_fingerprint.get(read.fingerprint, [])
            owner = self.known.get(path)
            own = None if owner is None else owner.comic.id
            targets[path] = same[0] if len(same) == 1 else own
        with self.sessions() as session:
            row = session.get(Library, self.library_id)
            if row is None:
                return
            library_type = row.type
            fields = _fields_of(session, [i for i in targets.values() if i is not None])
        for path, target in targets.items():
            rows = [] if target is None else fields.get(target, [])
            metadata = self.held[path].metadata
            merged = _merged(rows, metadata, library_type, path, stale=True)
            self.documents.of(_values(merged), path)

    def _defer(self, fresh: set[str]) -> None:
        """Puts off every held file that is tied to something not known for certain.

        A held path ties what is at it now to what its comic was. If either is in doubt, both
        are, and so on along a chain of renames. In doubt are the comics of the ``fresh``
        unread files, and, while there is any such file, what a changed path held before if no
        other file has it now, as it may be in that one.

        So each scan that brings another new unreadable file puts those changed paths off
        again, and a steady stream of them can do so without end. Nothing is lost by it: the
        records stay as they were.
        """
        ties: dict[str, set[str]] = {}
        for path, read in self.held.items():
            owner = self.known.get(path)
            both = (read.fingerprint, None if owner is None else owner.fingerprint)
            ties[path] = {fingerprint for fingerprint in both if fingerprint is not None}
        doubted = [self.thought[path] for path in fresh if path in self.thought]
        if fresh:
            held = {read.fingerprint for read in self.held.values()}
            doubted += [
                owner.fingerprint
                for path in self.held
                if (owner := self.known.get(path)) is not None
                and owner.fingerprint is not None
                and owner.fingerprint not in held
            ]
        tied: defaultdict[str, list[str]] = defaultdict(list)
        for path, fingerprints in ties.items():
            for fingerprint in fingerprints:
                tied[fingerprint].append(path)
        while doubted:
            for path in tied.pop(doubted.pop(), ()):
                if path in self.held:
                    del self.held[path]
                    self.ctx.item_failed(path, _LATER)
                    doubted.extend(ties[path])

    def _still_wanted(self, considered: list[_Known]) -> set[int]:
        """Comics that are not to be marked missing while some file is still unread.

        Once marked, one is no longer preferred over an older missing comic with the same
        pages, and a move still to be seen would be lost.
        """
        older = {k.fingerprint for k in considered if k.comic.status is FileStatus.MISSING}
        return {
            k.comic.id
            for k in considered
            if k.comic.status is not FileStatus.MISSING
            and k.fingerprint is not None
            and k.fingerprint in older
        }

    def _check_before_finishing(self, *, may_be_missing: bool) -> None:
        self.ctx.raise_if_cancelled()
        self._same_root()
        if may_be_missing:
            # The whole listing again, as comics are about to be taken as gone.
            try:
                there = next(find_comics(self.storage, lambda item: None), None) is not None
            except OSError:
                there = False
            if self.found_any and not there:
                raise _OfflineError(_GONE)
        if not _reachable(self.storage, self.found_any):
            raise _OfflineError(_GONE)

    def _apply_moves(
        self,
        session: Session,
        library: Library,
        considered: list[_Known],
        vanished: set[int],
        listed: set[str],
    ) -> list[int]:
        """Writes the held and damaged results, following moved comics.

        Returns the comics that are now gone.
        """
        # A record that was never read, so a moved comic may take its place.
        spare = self._spare(session, {p for p in self.held if p in self.known})
        new = {
            path: read.fingerprint
            for path, read in self.held.items()
            if read.fingerprint is not None
            and (
                (k := self.known.get(path)) is None
                or k.fingerprint is not None
                or k.comic.id in spare
            )
        }
        damaged_ids = {comic_id for comic_id, _ in self.damaged}
        # Comics that left their path in this scan, and those that had already gone. One
        # that is waiting to be confirmed as missing is still not marked, so it is in the
        # first, as is one whose file has just turned out damaged.
        left: dict[int, str] = {}
        missing: dict[int, str] = {}
        for k in considered:
            if k.fingerprint is None or not self._left(k, listed, damaged_ids):
                continue
            path, status = k.comic.relative_path, k.comic.status
            stayed_damaged = (
                status is FileStatus.UNREADABLE and k.comic.id in damaged_ids and path in listed
            )
            gone_before = status is FileStatus.MISSING or stayed_damaged
            (missing if gone_before else left)[k.comic.id] = k.fingerprint
        moves = match_moves(new, left, missing)
        # A comic may have been removed by hand while the files were being read.
        rows = _comics_of(session, [*left, *missing])
        moves = {path: comic_id for path, comic_id in moves.items() if comic_id in rows}
        moved = set(moves.values())

        displaced: list[int] = []
        items: list[tuple[int | None, _Read]] = []
        for path, read in self.held.items():
            owner = self.known.get(path)
            mover = moves.get(path)
            if mover is None:
                # The path's own comic takes the new content, unless it has moved on.
                items.append(
                    (None if owner is None or owner.comic.id in moved else owner.comic.id, read)
                )
                continue
            items.append((mover, read))
            if owner is None or owner.comic.id in moved:
                continue
            if owner.fingerprint is None:
                # It may have been removed by hand since it was looked up.
                if (never_read := session.get(Comic, owner.comic.id)) is not None:
                    session.delete(never_read)
            else:
                displaced.append(owner.comic.id)

        # Paths are unique, so every comic leaves its old one before any takes a new one.
        for comic in _comics_of(session, [*moved, *displaced]).values():
            comic.relative_path = comic.disk_path = _no_file(comic.id, comic.relative_path)
        session.flush()
        # A damaged file whose comic is found elsewhere gets a record of its own.
        damaged = [(None if owner in moved else owner, read) for owner, read in self.damaged]
        _store(session, library, [*items, *damaged], self.documents)

        was_there = {k.comic.id for k in considered if k.comic.status is not FileStatus.MISSING}
        return sorted((vanished - moved) | (set(displaced) & was_there))

    def _left(self, known: _Known, listed: set[str], damaged: set[int]) -> bool:
        """Whether what the comic held may now be somewhere else."""
        path = known.comic.relative_path
        if path not in listed or known.comic.id in damaged:
            return True
        # A file that can't be read, and is not the one the record was made from. One whose
        # size and time still match is taken to be the same file.
        if path in self.thought and self.unread[path] != [known.comic.size, known.comic.mtime_ns]:
            return True
        read = self.held.get(path)
        return read is not None and read.fingerprint != known.fingerprint

    def _spare(self, session: Session, paths: set[str]) -> set[int]:
        """Of the comics at these paths that were never read, those with nothing of the user's."""
        ids = [self.known[p].comic.id for p in paths if self.known[p].fingerprint is None]
        kept: set[int] = set()
        for start in range(0, len(ids), _CHUNK):
            chunk = ids[start : start + _CHUNK]
            kept.update(
                session.scalars(
                    select(ReadingProgress.comic_id).where(ReadingProgress.comic_id.in_(chunk))
                )
            )
            kept.update(
                session.scalars(
                    select(ComicField.comic_id).where(
                        ComicField.comic_id.in_(chunk),
                        ComicField.source.in_((Source.PLUGIN, Source.USER)),
                    )
                )
            )
        return set(ids) - kept


def queue_all_scans(sessions: sessionmaker[Session], queue: JobQueue) -> None:
    """Queues a scan of every library, offline ones too, so that they recover by themselves."""
    with write_transaction(sessions) as session:
        for library_id in session.scalars(select(Library.id).order_by(Library.id)):
            queue_scan(queue, SqliteRepositories(session), library_id)


def scan_library(
    ctx: JobContext,
    payload: dict[str, Any],
    *,
    sessions: sessionmaker[Session],
    settings: Settings,
) -> None:
    """The ``scan`` job: ``payload`` names the ``library_id``. Changes no library file."""
    library_id = payload["library_id"]
    with sessions() as session:
        library = session.get(Library, library_id)
        if library is None:
            return
        name = library.name
        storage = storage_for(library, settings.libraries_dir)
    scan = _Scan(ctx, sessions, settings.config_dir, storage, library_id)
    try:
        scan.run()
    except _OfflineError as offline:
        with scan.write() as session:
            scan.library(session).status = LibraryStatus.OFFLINE
        ctx.item_failed(name, str(offline))
