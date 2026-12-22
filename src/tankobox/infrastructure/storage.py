"""Where a library's files are. ``storage_for`` is the only way other code reaches them.

Paths given to and returned by a ``Storage`` are relative to its root and use ``/``. Nothing
here changes a library, apart from the temporary file that ``probe_write`` creates and removes.
"""

import errno
import logging
import os
import unicodedata
from collections.abc import Callable, Iterator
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
        """

    def source(self, disk_path: str) -> ComicSource:
        """A file, or a folder of images, to open with ``open_comic``."""

    def probe_write(self) -> WriteAccess:
        """Tests whether files can be created and removed in the root."""


def _is_ignored(name: str) -> bool:
    return name.startswith(".") or name.casefold() in _SYSTEM_NAMES


def _is_utf8(name: str) -> bool:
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
            if _is_ignored(entry.name) or not _is_utf8(entry.name):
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
        root = self._root()
        seen: set[str] = set()
        links = 0
        pending = [""]
        while pending:
            folder = pending.pop()
            subfolders = []
            for entry in _scan(root / folder):
                if _is_ignored(entry.name):
                    continue
                path = f"{folder}/{entry.name}" if folder else entry.name
                try:
                    if entry.is_symlink():
                        links += 1
                        continue
                    is_folder = entry.is_dir(follow_symlinks=False)
                    # Opening a pipe or a device can hang, so only regular files are listed.
                    if not is_folder and not entry.is_file(follow_symlinks=False):
                        continue
                    status = None if is_folder else entry.stat(follow_symlinks=False)
                except FileNotFoundError:
                    continue
                except OSError as error:
                    raise _unavailable(error) from error
                if not _is_utf8(entry.name):
                    printable = path.encode(errors="backslashreplace").decode()
                    report(Skipped(printable, "Its name is not valid UTF-8. Rename it."))
                elif status is None:
                    subfolders.append(path)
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
        if links:
            log.info("skipped %d symbolic link(s)", links)

    def source(self, disk_path: str) -> ComicSource:
        path = resolve_inside(self._root(), disk_path)

        def open_file() -> BinaryIO:
            return resolve_inside(self._root(), disk_path).open("rb")

        return ComicSource(path.name, open_file, path)

    def probe_write(self) -> WriteAccess:
        try:
            probe = self._root() / f"{_PROBE_PREFIX}{uuid4().hex}"
            # Exclusive, so that it can never be a file that was already there.
            descriptor = os.open(probe, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except StorageUnavailable as error:
            return WriteAccess(False, error.reason)
        except OSError as error:
            return WriteAccess(False, _write_failure(error))
        try:
            try:
                os.close(descriptor)
            finally:
                self._remove(probe)
        except OSError as error:
            return WriteAccess(False, _write_failure(error))
        return WriteAccess(True)

    def _remove(self, probe: Path) -> None:
        try:
            probe.unlink(missing_ok=True)
        except OSError:
            log.warning("the test file %s could not be removed", probe.name)
            raise


def storage_for(library: Library, libraries_dir: Path) -> Storage:
    """The storage holding ``library``, whose ``root_path`` is below ``libraries_dir``."""
    if library.location != "local":
        raise ValueError(f"there is no storage for a {library.location} library yet")
    return LocalStorage(libraries_dir / library.root_path, within=libraries_dir)
