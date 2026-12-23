"""The libraries folder on this computer."""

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


class LocalLibraryFolders:
    """``storage_for`` reaches the files of a library that exists. The folder picker, and a folder
    that is about to be a library, have no library record yet, so they are asked about here with
    ``LocalStorage``. Everything here is about the local libraries folder; another kind of storage
    needs its own way of choosing a folder.
    """

    def __init__(self, root: Path) -> None:
        self._root = root

    @property
    def root(self) -> Path:
        return self._root

    def resolve(self, path: str) -> Path:
        try:
            return resolve_inside(self._root, path)
        except PathOutsideRoot:
            raise OutsideLibraries from None

    def subfolders(self, path: str) -> list[str]:
        try:
            return LocalStorage(self._root).folders(path)
        except PathOutsideRoot:
            raise OutsideLibraries from None
        except StorageUnavailable as error:
            raise FolderUnreadable(error.reason) from None

    def probe_write(self, path: str) -> WriteAccess:
        return LocalStorage(self._root / path, within=self._root).probe_write()

    def recheck_write(self, library: LibraryLocation) -> WriteAccess | None:
        storage = storage_for(library, self._root)
        return storage.probe_write() if storage.check() is StorageStatus.OK else None
