"""The libraries folder on this computer."""

import unicodedata
from collections.abc import Sequence
from pathlib import Path

from tankobox.application.ports.folders import (
    FolderUnreadable,
    LibraryLocation,
    OutsideLibraries,
    WriteAccess,
)
from tankobox.application.ports.storage import PathOutsideRoot, StorageStatus, StorageUnavailable
from tankobox.infrastructure.safe_path import resolve_inside
from tankobox.infrastructure.storage import LocalStorage, storage_for


def _folded(path: Path) -> list[str]:
    return [unicodedata.normalize("NFC", part).casefold() for part in path.parts]


def _same_folder(one: Path, other: Path) -> bool:
    try:
        return one.samefile(other)
    except OSError:
        return False


def _contains(outer: Path, inner: Path) -> bool:
    """True if ``inner`` is ``outer`` or below it. Both are resolved paths.

    The file system is asked whether two spellings are one folder, so this follows its rules on
    case. A folder that is away can't be asked about, and then case is ignored.
    """
    if not (outer.exists() and inner.exists()):
        return _folded(inner)[: len(outer.parts)] == _folded(outer)
    return any(part == outer or _same_folder(part, outer) for part in (inner, *inner.parents))


class LocalLibraryFolders:
    """``storage_for`` reaches the files of a library that exists. The folder picker, and a folder
    that is about to be a library, have no library record yet, so they are asked about here with
    ``LocalStorage``. Everything here is about the local libraries folder; another kind of storage
    needs its own way of choosing a folder.
    """

    def __init__(self, root: Path) -> None:
        self._root = root

    def is_mounted(self) -> bool:
        return self._root.is_dir()

    def _target(self, path: str) -> Path:
        try:
            return resolve_inside(self._root, path)
        except PathOutsideRoot:
            raise OutsideLibraries from None

    def resolve(self, path: str) -> str:
        relative = self._target(path).relative_to(self._root.resolve()).as_posix()
        return "" if relative == "." else relative

    def overlapping(self, path: str, others: Sequence[str]) -> int | None:
        target = self._target(path)
        for index, root_path in enumerate(others):
            other = (self._root / root_path).resolve()
            if _contains(other, target) or _contains(target, other):
                return index
        return None

    def subfolders(self, path: str) -> list[str]:
        try:
            return LocalStorage(self._root).folders(path)
        except PathOutsideRoot:
            raise OutsideLibraries from None
        except StorageUnavailable as error:
            raise FolderUnreadable(error.reason) from None

    def holds_anything(self, path: str) -> bool:
        try:
            return LocalStorage(self._root).holds_anything(path)
        except PathOutsideRoot:
            raise OutsideLibraries from None
        except StorageUnavailable as error:
            raise FolderUnreadable(error.reason) from None

    def probe_write(self, path: str) -> WriteAccess:
        return LocalStorage(self._root / path, within=self._root).probe_write()

    def recheck_write(self, library: LibraryLocation) -> WriteAccess | None:
        storage = storage_for(library, self._root)
        return storage.probe_write() if storage.check() is StorageStatus.OK else None
