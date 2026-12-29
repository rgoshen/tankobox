"""Scanning a library: bringing the database up to date with the files in it.

A wrong answer here makes comics look lost, or gives one comic's progress to another. So a
library that may not be all there changes nothing, comics are followed by fingerprint rather
than by name, and marking comics missing is the last thing done, in one transaction.

A comic whose file another comic now has keeps its record under a path no file can have
(``_no_file``), until it is marked missing or found again.

The job can stop anywhere and be run again. What it writes before the last step is only what
it would write however the rest turns out.
"""

import time
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from contextlib import closing
from dataclasses import replace
from typing import Any

from tankobox.application.catalog import Documents
from tankobox.application.jobs import JobContext, JobQueue
from tankobox.application.libraries import queue_scan
from tankobox.application.listing import find_comics, nfc
from tankobox.application.ports.comics import OpenComic, ParseComicInfo
from tankobox.application.ports.images import CoverStore, Drawing
from tankobox.application.ports.scanning import (
    FileContent,
    KnownRecord,
    Metadata,
    ScannedLibrary,
    ScanRepositories,
    StoredComic,
)
from tankobox.application.ports.storage import (
    DiskFile,
    Skipped,
    Storage,
    Storages,
    StorageStatus,
    StorageUnavailable,
)
from tankobox.application.ports.unit_of_work import UnitOfWork
from tankobox.application.scan_reading import Failed, Read, read_all, system_words
from tankobox.application.tidying import tidy_after_scan
from tankobox.domain.comic import FileStatus, LibraryStatus, LibraryType, Source
from tankobox.domain.filename import parse_filename
from tankobox.domain.merge import CHOSEN_SOURCES, FieldValue, merge_scan
from tankobox.domain.scan_plan import match_moves, may_be_marked, plan_scan
from tankobox.domain.search import Document, real_path, sort_keys

# Comics written at a time, so that they appear while the scan runs.
BATCH = 50
# Comics of another type of library whose names are read again in one transaction.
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


# Writing


def _no_file(comic_id: int, relative_path: str) -> str:
    """A path for a comic whose own has gone to another. No file can have it."""
    return f"/{comic_id}/{real_path(relative_path)}"


def is_parked(comic_id: int, disk_path: str) -> bool:
    """Whether ``disk_path`` is the `_no_file` path parked for ``comic_id``: a path
    no file can have, until the comic is marked missing or found again."""
    return disk_path.startswith(f"/{comic_id}/")


def _merged(
    stored: Mapping[str, FieldValue],
    metadata: dict[str, str],
    library_type: LibraryType,
    path: str,
    *,
    stale: bool,
) -> dict[str, FieldValue]:
    """The fields a comic at ``path`` is to have. ``stale`` if its name or type has changed."""
    kept = dict(stored)
    # What the old name or the old type gave no longer holds.
    if stale:
        kept = {n: v for n, v in kept.items() if v.locked or v.source is not Source.FILENAME}
    return merge_scan(kept, metadata, parse_filename(real_path(path), library_type)).fields


def _values(fields: dict[str, FieldValue]) -> dict[str, str]:
    return {name: field.value for name, field in fields.items()}


def _describe(
    repos: ScanRepositories,
    comic: StoredComic,
    metadata: dict[str, str],
    library_type: LibraryType,
    documents: Documents,
    *,
    renamed: bool,
) -> Document:
    """Brings a comic's fields up to date with what its file and name now say.

    Returns what is to be indexed for it.
    """
    stale = renamed or comic.filename_type != library_type
    merged = _merged(comic.fields, metadata, library_type, comic.relative_path, stale=stale)
    values = _values(merged)
    repos.scans.describe(
        comic.id, Metadata(library_type, merged, *sort_keys(values, comic.relative_path))
    )
    return documents.of(values, comic.relative_path)


def _content(read: Read) -> FileContent:
    return FileContent(
        read.file.relative_path,
        read.file.disk_path,
        read.format,
        read.file.size,
        read.file.mtime_ns,
        read.page_count,
        read.fingerprint,
        FileStatus.PRESENT if read.damaged is None else FileStatus.UNREADABLE,
        read.damaged,
    )


def _store(
    repos: ScanRepositories,
    library_id: int,
    library_type: LibraryType,
    items: Sequence[tuple[int | None, Read]],
    documents: Documents,
) -> None:
    """Writes what was read to the comic with the id, or to a new comic where there is none."""
    comics = repos.scans.comics([comic_id for comic_id, _ in items if comic_id is not None])
    # New comics — those with no id yet, and those whose record was removed while the scan
    # was reading — are written together, with one flush: a scan that displaces many of
    # them would otherwise hold the write lock for a flush per comic.
    new_ids = iter(
        repos.scans.add_many(
            library_id,
            [
                _content(read)
                for comic_id, read in items
                if comic_id is None or comic_id not in comics
            ],
        )
    )
    changed: dict[int, Document] = {}
    for comic_id, read in items:
        # Taken out, so that what has been written is not all held until the end.
        comic = None if comic_id is None else comics.pop(comic_id, None)
        content = _content(read)
        renamed = False
        if comic is None:
            new_id = next(new_ids)
            comic = StoredComic(new_id, content.relative_path, content.fingerprint, None, {})
        elif read.damaged is not None and comic.fingerprint is not None:
            # It was a good comic once: everything about it is kept.
            repos.scans.mark_damaged(
                comic.id, content.disk_path, content.size, content.mtime_ns, read.damaged
            )
            continue
        else:
            renamed = comic.relative_path != content.relative_path
            repos.scans.replace_content(comic.id, content)
            comic = replace(comic, relative_path=content.relative_path)
        changed[comic.id] = _describe(
            repos, comic, read.metadata, library_type, documents, renamed=renamed
        )
    repos.search_index.write(changed)


class _OfflineError(Exception):
    """The library is not all there, so nothing more may change."""


class _Scan:
    def __init__(
        self,
        ctx: JobContext,
        uow: UnitOfWork[ScanRepositories],
        covers: CoverStore,
        drawing: Drawing,
        open_comic: OpenComic,
        parse_comicinfo: ParseComicInfo,
        storage: Storage,
        library_id: int,
    ) -> None:
        self.ctx = ctx
        self.uow = uow
        self.covers = covers
        self.drawing = drawing
        self.open_comic = open_comic
        self.parse_comicinfo = parse_comicinfo
        self.storage = storage
        self.library_id = library_id
        self.known: dict[str, KnownRecord] = {}
        # Read results that wait for all the others: possible moves, and comics gone bad.
        self.held: dict[str, Read] = {}
        # Paths whose read was put off by a file that could not be read: their comics are
        # undecided this scan, so a confirmation of them stays approved for the next one.
        self.deferred: set[str] = set()
        self.damaged: list[tuple[int, Read]] = []
        self.batch: list[tuple[int | None, Read]] = []
        # The size and modified time of each file whose content is not known this time, and of
        # each the last time. And what the comics at those paths are thought to hold.
        self.unread: dict[str, list[int]] = {}
        self.unread_before: dict[str, list[int]] = {}
        self.thought: dict[str, str] = {}
        self.candidates: set[str] = set()
        # Comics that were never read but have something of the user's: after a move they
        # are displaced like fingerprinted ones, not given another comic's pages.
        self.userful: set[int] = set()
        self.found_any = False
        self._seen_at = 0.0
        # Raises once the root is not the folder that was listed. Set by ``run``.
        self._same_root: Callable[[], None] = lambda: None
        # Text folded before the last step's lock, for the move step. Nothing else is kept, or a
        # first scan would hold the text of the whole library until it ends.
        self.documents = Documents()

    def library(self, repos: ScanRepositories) -> ScannedLibrary:
        """The library, in a write transaction, once it is sure the job should still write."""
        # Removing a library cancels its jobs, so this comes first.
        self.ctx.raise_if_cancelled_in(repos)
        library = repos.scans.library(self.library_id)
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
                error.reason if isinstance(error, StorageUnavailable) else system_words(error)
            ) from error
        self.found_any = bool(found)
        everything = self._load()
        with self.uow.read() as repos:
            library = repos.scans.library(self.library_id)
            self.unread_before = {} if library is None else dict(library.unread_files)
            marked = library is not None and library.just_moved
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
        if marked:
            # A record that was never read keeps its protection when it has something of
            # the user's; one with nothing of theirs may take new content, as the plan says.
            never_read = [
                k.comic.id
                for k in considered
                if k.fingerprint is None and k.comic.relative_path in to_read
            ]
            if never_read:
                with self.uow.read() as repos:
                    self.userful = repos.scans.with_progress_or_values_from(
                        never_read, CHOSEN_SOURCES
                    )
        self._read(plan.to_read)
        self._finish(considered, plan.vanished, listed, unlisted=bool(unlisted))

    def _load(self) -> list[KnownRecord]:
        with self.uow.read() as repos:
            return repos.scans.known(self.library_id)

    def _unlisted(
        self, everything: list[KnownRecord], found: list[DiskFile], skipped: list[Skipped]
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
        renamed = {
            k.comic.id: file.disk_path
            for file in found
            if file.relative_path not in unread
            and (k := self.known[file.relative_path]).comic.disk_path != file.disk_path
        }
        with self.uow.write() as repos:
            library_type = self.library(repos).type
            repos.scans.set_status(self.library_id, LibraryStatus.ONLINE)
            repos.scans.record_disk_names(renamed)
        self._rederive(library_type)

    def _rederive(self, library_type: LibraryType) -> None:
        """Reads names again for comics whose values were worked out for another library type.

        An empty type also means that the name is to be read again.
        """
        # Those about to be read too: a damaged one keeps its values whatever the read gives.
        with self.uow.read() as repos:
            stale = repos.scans.typed_otherwise(self.library_id, library_type)
        for start in range(0, len(stale), _CHUNK):
            with self.uow.write() as repos:
                self.library(repos)
                changed = {
                    comic.id: _describe(repos, comic, {}, library_type, Documents(), renamed=False)
                    for comic in repos.scans.comics(stale[start : start + _CHUNK]).values()
                }
                repos.search_index.write(changed)

    def _read(self, files: list[DiskFile]) -> None:
        total = len(files)
        with closing(
            read_all(
                self.storage,
                files,
                self.covers,
                self.drawing,
                self.open_comic,
                self.parse_comicinfo,
                self.ctx.raise_if_cancelled,
            )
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

    def _sort(self, result: Read | Failed) -> None:
        """Decides whether what was read can be written now or must wait."""
        path = result.file.relative_path
        known = self.known.get(path)
        fingerprint = None if known is None else known.fingerprint
        comic_id = None if known is None else known.comic.id
        if isinstance(result, Failed) or result.damaged is not None:
            self.unread[path] = [result.file.size, result.file.mtime_ns]
        if isinstance(result, Failed):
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
            fingerprint is None
            and result.fingerprint not in self.candidates
            and (comic_id is None or comic_id not in self.userful)
        ):
            self.batch.append((comic_id, result))
        else:
            self.held[path] = result

    def _write_batch(self) -> None:
        if not self.batch:
            return
        # What was read is not written if it may be from another folder than the one listed.
        self._same_root()
        with self.uow.write() as repos:
            library = self.library(repos)
            _store(repos, self.library_id, library.type, self.batch, Documents())
        self.batch = []

    def _finish(
        self, considered: list[KnownRecord], vanished: list[int], listed: set[str], unlisted: bool
    ) -> None:
        """Moves, then comics that are gone, all in one transaction."""
        # A file that was already like this the last time is not waited for any longer.
        fresh = {path for path, seen in self.unread.items() if self.unread_before.get(path) != seen}
        self._defer(fresh)
        total = sum(k.comic.status is not FileStatus.MISSING for k in considered)
        self._prepare(considered)
        self._check_before_finishing(may_be_missing=bool(vanished) or bool(self.held))
        with self.uow.write() as repos:
            library = self.library(repos)
            gone, moved = self._apply_moves(
                repos, library.type, considered, set(vanished), listed, library.just_moved
            )
            approved = set(library.approved_ids)
            marked = may_be_marked(
                total,
                set(gone),
                set(library.waiting_ids),
                approved,
                only_confirmed=library.just_moved,
            )
            asked = [comic_id for comic_id in gone if comic_id not in marked]
            if fresh:
                marked -= self._still_wanted(considered) - approved
            repos.scans.mark_missing([comic_id for comic_id in gone if comic_id in marked])
            # A scan settles the library when nothing waits, nothing is newly unreadable,
            # and the listing showed every known comic: a record whose file the listing
            # could not show might take another comic's pages once it can be shown. While
            # the mark is there, a file the scan could not read that differs from the
            # record at its path holds it too: that file has never been read, and a record
            # taking its pages would hand the comic's progress to another file.
            settled = not asked and not fresh and not unlisted
            if settled and library.just_moved and self._unreconciled():
                settled = False
            # An approval is spent when the scan resolved the comic: marked it gone, or
            # found it. One it could not decide stays for the next scan while the mark is
            # up — a file put off, a comic the listing could not show, or one gone that
            # was not marked. Settling spends them all.
            undecided = {self.known[path].comic.id for path in self.deferred if path in self.known}
            # A comic whose own file the scan could not read — or that came out damaged —
            # is not resolved either: its approval stays while the mark is up, unless the
            # comic was followed to another path, which resolves it.
            undecided |= {
                self.known[path].comic.id
                for path in self.unread
                if path in self.known and self.known[path].comic.id not in moved
            }
            found = {k.comic.id for k in considered} - undecided - set(gone)
            kept = sorted(approved - marked - found)
            repos.scans.record_scan(self.library_id, asked, self.unread, settled=settled, kept=kept)

    def _prepare(self, considered: list[KnownRecord]) -> None:
        """Folds what the held comics will be searched by, before the write lock is taken.

        It guesses which record each will go to. A wrong guess only means that text is folded
        again under the lock.
        """
        by_fingerprint: defaultdict[str | None, list[int]] = defaultdict(list)
        for k in considered:
            by_fingerprint[k.fingerprint].append(k.comic.id)
        with self.uow.read() as repos:
            library = repos.scans.library(self.library_id)
            if library is None:
                return
            library_type = library.type
            targets: dict[str, int | None] = {}
            for path, read in self.held.items():
                same = by_fingerprint.get(read.fingerprint, [])
                owner = self.known.get(path)
                if len(same) == 1:
                    targets[path] = same[0]
                elif (
                    library.just_moved
                    and owner is not None
                    and (owner.fingerprint is not None or owner.comic.id in self.userful)
                ):
                    # After a move the file becomes a comic of its own, with none of the
                    # old record's fields: guessing from them folds the wrong text, and it
                    # is folded again under the lock.
                    targets[path] = None
                else:
                    targets[path] = None if owner is None else owner.comic.id
            fields = repos.scans.fields([i for i in targets.values() if i is not None])
        for path, target in targets.items():
            stored = {} if target is None else fields.get(target, {})
            metadata = self.held[path].metadata
            merged = _merged(stored, metadata, library_type, path, stale=True)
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
                    self.deferred.add(path)
                    self.ctx.item_failed(path, _LATER)
                    doubted.extend(ties[path])

    def _still_wanted(self, considered: list[KnownRecord]) -> set[int]:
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

    def _unreconciled(self) -> bool:
        """Whether a file this scan could not read is not as the record at its path has it.

        Such a file has never been read since the library moved, and the record there still
        describes the file from before. A file unreadable before the move and unchanged
        matches its record, and a file with no record is nobody's; neither holds the mark.
        """
        return any(
            seen != [record.comic.size, record.comic.mtime_ns]
            for path, seen in self.unread.items()
            if (record := self.known.get(path)) is not None
        )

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
        repos: ScanRepositories,
        library_type: LibraryType,
        considered: list[KnownRecord],
        vanished: set[int],
        listed: set[str],
        just_moved: bool,
    ) -> tuple[list[int], set[int]]:
        """Writes the held and damaged results, following moved comics.

        Returns the comics that are now gone, and those that moved.
        """
        # A record that was never read, so a moved comic may take its place.
        spare = self._spare(repos, {p for p in self.held if p in self.known})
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
        still = repos.scans.existing([*left, *missing])
        moves = {path: comic_id for path, comic_id in moves.items() if comic_id in still}
        moved = set(moves.values())

        displaced: list[int] = []
        items: list[tuple[int | None, Read]] = []
        for path, read in self.held.items():
            owner = self.known.get(path)
            mover = moves.get(path)
            if mover is None:
                if (
                    just_moved
                    and owner is not None
                    and owner.comic.id not in moved
                    and (owner.fingerprint is not None or owner.comic.id in self.userful)
                ):
                    # After a move, a different comic at a known path is a new comic: the
                    # record keeps its pages — or, when it was never read, its user's marks
                    # — and is treated as gone, unless found elsewhere. A record that was
                    # never read and has nothing of the user's still takes the content.
                    displaced.append(owner.comic.id)
                    items.append((None, read))
                    continue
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
                repos.scans.remove(owner.comic.id)
            else:
                displaced.append(owner.comic.id)

        # Paths are unique, so every comic leaves its old one before any takes a new one.
        repos.scans.move_aside([*moved, *displaced], _no_file)
        # A damaged file whose comic is found elsewhere gets a record of its own.
        damaged = [(None if owner in moved else owner, read) for owner, read in self.damaged]
        _store(repos, self.library_id, library_type, [*items, *damaged], self.documents)

        was_there = {k.comic.id for k in considered if k.comic.status is not FileStatus.MISSING}
        return sorted((vanished - moved) | (set(displaced) & was_there)), moved

    def _left(self, known: KnownRecord, listed: set[str], damaged: set[int]) -> bool:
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

    def _spare(self, repos: ScanRepositories, paths: set[str]) -> set[int]:
        """Of the comics at these paths that were never read, those with nothing of the user's."""
        ids = [self.known[p].comic.id for p in paths if self.known[p].fingerprint is None]
        return set(ids) - repos.scans.with_progress_or_values_from(ids, CHOSEN_SOURCES)


def queue_all_scans(uow: UnitOfWork[ScanRepositories], queue: JobQueue) -> None:
    """Queues a scan of every library, offline ones too, so that they recover by themselves."""
    with uow.write() as repos:
        for library_id in repos.scans.library_ids():
            queue_scan(queue, repos, library_id)


def scan_library(
    ctx: JobContext,
    payload: dict[str, Any],
    *,
    uow: UnitOfWork[ScanRepositories],
    covers: CoverStore,
    drawing: Drawing,
    open_comic: OpenComic,
    parse_comicinfo: ParseComicInfo,
    storages: Storages,
) -> None:
    """The ``scan`` job: ``payload`` names the ``library_id``. Changes no library file."""
    library_id = payload["library_id"]
    with uow.read() as repos:
        library = repos.scans.library(library_id)
        if library is None:
            return
        storage = storages(library.location)
    scan = _Scan(ctx, uow, covers, drawing, open_comic, parse_comicinfo, storage, library_id)
    try:
        scan.run()
    except _OfflineError as offline:
        with uow.write() as repos:
            scan.library(repos)
            repos.scans.set_status(library_id, LibraryStatus.OFFLINE)
        ctx.item_failed(library.name, str(offline))
    tidy_after_scan(ctx, uow, covers)
