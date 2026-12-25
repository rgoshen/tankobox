"""Where a library's files are. ``storage_for`` is the only way other code reaches them, apart
from ``application.libraries``, which uses ``LocalStorage`` for folders that are not yet a library.

Paths given to and returned by a ``Storage`` are relative to its root and use ``/``. Nothing
here changes a library, apart from the temporary file that ``probe_write`` creates and removes.
"""

import errno
import logging
import os
import re
import stat
import unicodedata
from collections.abc import Callable, Iterable, Iterator
from contextlib import AbstractContextManager, contextmanager, suppress
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path, PurePosixPath
from typing import BinaryIO, Protocol
from uuid import uuid4

from tankobox.infrastructure.archives import ComicSource
from tankobox.infrastructure.safe_path import PathOutsideRoot, resolve_inside
from tankobox.infrastructure.tables import Library

log = logging.getLogger(__name__)

_PROBE_PREFIX = ".tankobox-probe-"
_PROBE_NAME = re.compile(re.escape(_PROBE_PREFIX) + r"[0-9a-f]{32}")
_PROBE_BYTES = b"tankobox"
_FOLDER = os.O_RDONLY | os.O_DIRECTORY
# Folders that NAS boxes and operating systems keep for themselves. Compared without case.
_SYSTEM_NAMES = frozenset(
    name.casefold()
    for name in (
        "@eaDir",
        "#recycle",
        "#snapshot",
        "$RECYCLE.BIN",
        "System Volume Information",
        "lost+found",
        "__MACOSX",
    )
)
_PERMISSIONS = "Give the user set by PUID and PGID"
_CHANGED = "The folder changed while it was being read."


class StorageStatus(StrEnum):
    OK = "ok"
    OFFLINE = "offline"
    SIGN_IN_NEEDED = "sign_in_needed"


class StorageUnavailable(OSError):  # noqa: N818 (the name the design uses)
    """The storage, or a folder in it, can't be read. ``reason`` can be shown to the user."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class DiskFile:
    # NFC, for comparing with what was found before.
    relative_path: str
    # Exactly as the storage names it, for opening.
    disk_path: str
    size: int
    mtime_ns: int


@dataclass(frozen=True)
class Skipped:
    """A file or folder that can't be listed as a ``DiskFile``. Both fields can be shown."""

    path: str
    reason: str


@dataclass(frozen=True)
class WriteAccess:
    writable: bool
    reason: str | None = None


class Storage(Protocol):
    def check(self) -> StorageStatus:
        """Whether the root can be listed. It may be empty."""

    def folders(self, path: str) -> list[str]:
        """The names of the visible folders in ``path``, sorted."""

    def walk(self, skipped: Callable[[Skipped], None] | None = None) -> Iterator[DiskFile]:
        """Every file below the root, apart from hidden, system and linked ones.

        Raises ``StorageUnavailable`` if any folder can't be listed, so that a partial listing is
        never taken for the whole. What can't be listed for its name goes to ``skipped``, or to
        the log without one: a name that isn't UTF-8 (a folder's contents are then left out), or
        a file whose NFC path another file already has.

        Ending normally means the listing is complete: a backend must raise instead if it loses
        the storage, or a folder is replaced, part way.
        """

    def hold_root(self) -> AbstractContextManager[Callable[[], None]]:
        """Holds on to the folder that is the root now, for as long as the block runs.

        What it gives raises ``StorageUnavailable`` once another folder is found at the root,
        such as the one a share was mounted on, however much is in it. Both raise it if the root
        can't be read.
        """

    def source(self, disk_path: str) -> ComicSource:
        """A file, or a folder of images, to open with ``open_comic``.

        Use it straight away. Where it leads is checked when it is made and on each ``open``,
        but readers that open ``local_path`` themselves (RAR, image folders) don't check again.
        """

    def probe_write(self) -> WriteAccess:
        """Tests whether files can be created and removed in the root."""


def is_ignored(name: str) -> bool:
    """True for hidden names and system folders, which are never looked at."""
    return name.startswith(".") or name.casefold() in _SYSTEM_NAMES


def is_utf8(name: str) -> bool:
    """False for a name the file system holds that can't be stored or sent."""
    try:
        name.encode()
    except UnicodeEncodeError:
        return False
    return True


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def _listing_order(entry: os.DirEntry[str]) -> tuple[bool, str]:
    # Composed names first, so that they win over a later copy that differs only in form.
    return entry.name != _nfc(entry.name), entry.name


def _unavailable(error: OSError) -> StorageUnavailable:
    if isinstance(error, FileNotFoundError):
        return StorageUnavailable("That folder doesn't exist.")
    if isinstance(error, NotADirectoryError):
        return StorageUnavailable("That is a file, not a folder.")
    if isinstance(error, PermissionError):
        return StorageUnavailable(
            f"Tankobox may not read this folder. {_PERMISSIONS} read access to it."
        )
    # Only the system's words: the rest of the error names paths.
    return StorageUnavailable(f"The folder can't be read: {error.strerror or 'unknown error'}.")


def _write_failure(error: OSError) -> str:
    if isinstance(error, PermissionError):
        return f"Tankobox may not write to this folder. {_PERMISSIONS} write access to it."
    if error.errno == errno.EROFS:
        return "This folder is mounted read-only."
    return f"Tankobox could not write to this folder: {error.strerror or 'unknown error'}."


def _left_behind(name: str) -> str:
    return (
        f"Tankobox could not remove its test file {name} from this folder. {_PERMISSIONS}"
        " permission to delete files in it."
    )


def _scan(directory: Path) -> list[os.DirEntry[str]]:
    """The whole of a folder's listing, or ``StorageUnavailable``."""
    try:
        with os.scandir(directory) as found:
            entries = sorted(found, key=_listing_order)
        # Without this the names can be read but none of the files.
        if not os.access(directory, os.X_OK):
            raise PermissionError(errno.EACCES, "Permission denied")
    except OSError as error:
        raise _unavailable(error) from error
    return entries


def _number(status: os.stat_result) -> int:
    return status.st_ino


@contextmanager
def _open_below(root: int, folder: str) -> Iterator[int]:
    """Opens a folder below ``root`` one name at a time, so that no link is ever followed."""
    descriptor = os.dup(root)
    try:
        for name in folder.split("/") if folder else []:
            inner = os.open(name, _FOLDER | os.O_NOFOLLOW, dir_fd=descriptor)
            os.close(descriptor)
            descriptor = inner
        yield descriptor
    finally:
        os.close(descriptor)


def _examine(
    entries: Iterable[os.DirEntry[str]],
) -> tuple[list[tuple[str, os.stat_result]], int]:
    """The files and folders in a listing with their details, and how many links it held."""
    found = []
    links = 0
    for entry in entries:
        if is_ignored(entry.name):
            continue
        try:
            if entry.is_symlink():
                links += 1
                continue
            # Opening a pipe or a device can hang, so only regular files are listed.
            if not (entry.is_dir(follow_symlinks=False) or entry.is_file(follow_symlinks=False)):
                continue
            found.append((entry.name, entry.stat(follow_symlinks=False)))
        except FileNotFoundError:
            # Gone, if its folder is still there afterwards. The caller makes sure of that.
            continue
    return found, links


class _Tree:
    """A folder being walked.

    A listing counts only if each folder is still the same one after it has been examined, so
    that a share that drops is never read as files that were removed. Folders are told apart by
    device and file number while held open, which keeps the number from being given away. Some
    network and FUSE file systems give a new number each time even so; where the root shows
    that, only the device is compared, which still changes when a share is mounted or unmounted.

    A share mounted below the root can drop between its parent's listing and its own. That shows
    in the device alone, as numbers noted that long ago may since have been forgotten: what is
    opened is then on the device of a folder above the share, not on the one it was listed on.
    """

    def __init__(self, root: Path) -> None:
        self._root = root
        self._descriptor = os.open(root, _FOLDER)
        self._numbered = True
        self._numbered = self._same(root.stat(), os.fstat(self._descriptor))

    @property
    def root(self) -> Path:
        """The path that was opened, with any link resolved."""
        return self._root

    def close(self) -> None:
        # After a forced unmount even this can fail, and it changes nothing about the listing.
        with suppress(OSError):
            os.close(self._descriptor)

    def _same(self, one: os.stat_result, other: os.stat_result) -> bool:
        if one.st_dev != other.st_dev:
            return False
        return not self._numbered or _number(one) == _number(other)

    def check_root(self) -> None:
        try:
            # After a forced unmount the path still works but the descriptor doesn't.
            same = self._same(self._root.stat(), os.fstat(self._descriptor))
        except OSError as error:
            raise _unavailable(error) from error
        if not same:
            raise StorageUnavailable(_CHANGED)

    def read(
        self, folder: str, listed: os.stat_result | None, above: frozenset[int]
    ) -> tuple[list[tuple[str, os.stat_result]], int, int]:
        """``_examine`` for a folder, and the device it is on.

        ``listed`` is what its parent's listing said it was, and ``above`` the devices of the
        folders from the root to that parent.
        """
        try:
            with _open_below(self._descriptor, folder) as descriptor:
                # Without this the names can be read but none of the files.
                os.stat(".", dir_fd=descriptor)
                opened = os.fstat(descriptor)
                with os.scandir(descriptor) as entries:
                    found, links = _examine(sorted(entries, key=_listing_order))
                now = (self._root / folder).lstat()
                if not self._same(now, opened):
                    raise StorageUnavailable(_CHANGED)
        except StorageUnavailable:
            raise
        except OSError as error:
            # A link or a file where a folder was listed.
            if error.errno in (errno.ENOTDIR, errno.ELOOP):
                raise StorageUnavailable(_CHANGED) from error
            raise _unavailable(error) from error
        # A share that drops leaves the folder it was mounted on, or one below that of the same
        # name, which is on the device of a folder further up, whatever it holds.
        if listed is not None and opened.st_dev != listed.st_dev and opened.st_dev in above:
            raise StorageUnavailable(_CHANGED)
        return found, links, opened.st_dev


def _log_skipped(item: Skipped) -> None:
    log.warning("skipped %s: %s", item.path, item.reason)


class LocalStorage:
    """A folder on this computer. With ``within``, the root must stay inside that folder."""

    def __init__(self, root: Path, within: Path | None = None) -> None:
        self._given = root
        self._within = within

    def _root(self) -> Path:
        """Checked each time, as a link may have been put in the way since."""
        if self._within is None:
            return self._given.resolve()
        try:
            return resolve_inside(self._within, self._given.relative_to(self._within).as_posix())
        except PathOutsideRoot:
            raise StorageUnavailable(
                "This folder now leads outside the libraries folder."
            ) from None

    def check(self) -> StorageStatus:
        try:
            _scan(self._root())
        except StorageUnavailable:
            return StorageStatus.OFFLINE
        return StorageStatus.OK

    def folders(self, path: str) -> list[str]:
        root = self._root()
        names = []
        for entry in _scan(resolve_inside(root, path)):
            if is_ignored(entry.name) or not is_utf8(entry.name):
                continue
            try:
                if not entry.is_dir():
                    continue
                if entry.is_symlink():
                    resolve_inside(root, PurePosixPath(path, entry.name).as_posix())
            except OSError, PathOutsideRoot:
                continue
            names.append(entry.name)
        return sorted(names, key=lambda name: (name.casefold(), name))

    def walk(self, skipped: Callable[[Skipped], None] | None = None) -> Iterator[DiskFile]:
        report = skipped or _log_skipped
        with self._tree() as tree:
            yield from self._walk_tree(tree, report)

    @contextmanager
    def hold_root(self) -> Iterator[Callable[[], None]]:
        with self._tree() as tree:

            def same_root() -> None:
                # A root that is a link may lead elsewhere now, while the folder it led to,
                # which is what was opened, is as it was.
                try:
                    root = self._root()
                except StorageUnavailable:
                    raise
                except OSError as error:
                    raise _unavailable(error) from error
                if root != tree.root:
                    raise StorageUnavailable(_CHANGED)
                tree.check_root()

            yield same_root

    @contextmanager
    def _tree(self) -> Iterator[_Tree]:
        try:
            tree = _Tree(self._root())
        except StorageUnavailable:
            raise
        except OSError as error:
            raise _unavailable(error) from error
        try:
            yield tree
        finally:
            tree.close()

    def _walk_tree(self, tree: _Tree, report: Callable[[Skipped], None]) -> Iterator[DiskFile]:
        seen: set[str] = set()
        links = 0
        # Each folder to read, with what its parent's listing said and the devices above it.
        pending: list[tuple[str, os.stat_result | None, frozenset[int]]] = [("", None, frozenset())]
        while pending:
            folder, listed, above = pending.pop()
            # The whole folder is examined and checked before any of it is passed on.
            found, skipped_links, device = tree.read(folder, listed, above)
            links += skipped_links
            subfolders = []
            for name, status in found:
                path = f"{folder}/{name}" if folder else name
                if not is_utf8(name):
                    printable = path.encode(errors="backslashreplace").decode()
                    report(Skipped(printable, "Its name is not valid UTF-8. Rename it."))
                elif stat.S_ISDIR(status.st_mode):
                    subfolders.append((path, status, above | {device}))
                elif (relative := _nfc(path)) in seen:
                    reason = (
                        "Another file has the same name, written with different Unicode"
                        " characters. Rename one of them."
                    )
                    report(Skipped(path, reason))
                else:
                    seen.add(relative)
                    yield DiskFile(relative, path, status.st_size, status.st_mtime_ns)
            pending.extend(reversed(subfolders))
        tree.check_root()
        if links:
            log.info("skipped %d symbolic link(s)", links)

    def source(self, disk_path: str) -> ComicSource:
        path = resolve_inside(self._root(), disk_path)

        def open_file() -> BinaryIO:
            return resolve_inside(self._root(), disk_path).open("rb")

        return ComicSource(path.name, open_file, path)

    def probe_write(self) -> WriteAccess:
        try:
            root = self._root()
            # A test file that could not be removed, or was left by a crash, goes first.
            for left in self._leftovers(root):
                if reason := self._remove(left):
                    return WriteAccess(False, reason)
            probe = root / f"{_PROBE_PREFIX}{uuid4().hex}"
            # Exclusive, so that it can never be a file that was already there.
            descriptor = os.open(probe, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except StorageUnavailable as error:
            return WriteAccess(False, error.reason)
        except OSError as error:
            return WriteAccess(False, _write_failure(error))
        failure = None
        try:
            try:
                # An empty file can be made on a full disk or past a quota.
                if os.write(descriptor, _PROBE_BYTES) != len(_PROBE_BYTES):
                    raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))
            finally:
                os.close(descriptor)
        except OSError as error:
            failure = _write_failure(error)
        failure = self._remove(probe) or failure
        return WriteAccess(failure is None, failure)

    def _leftovers(self, root: Path) -> list[Path]:
        with os.scandir(root) as entries:
            return [
                root / entry.name
                for entry in entries
                if _PROBE_NAME.fullmatch(entry.name) and entry.is_file(follow_symlinks=False)
            ]

    def _remove(self, probe: Path) -> str | None:
        """Why the test file is still there, or None once it has gone."""
        try:
            probe.unlink(missing_ok=True)
        except OSError as error:
            log.warning("the test file %s could not be removed", probe.name)
            if error.errno == errno.EROFS:
                return _write_failure(error)
            return _left_behind(probe.name)
        return None


def storage_for(library: Library, libraries_dir: Path) -> Storage:
    """The storage holding ``library``, whose ``root_path`` is below ``libraries_dir``."""
    if library.location != "local":
        raise ValueError(f"there is no storage for a {library.location} library yet")
    return LocalStorage(libraries_dir / library.root_path, within=libraries_dir)
