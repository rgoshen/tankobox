"""The file behind a comic whose images are asked for."""

import errno
from dataclasses import dataclass
from pathlib import Path

from tankobox.application.image_errors import (
    DiskFullError,
    FileUnavailableError,
    ImageError,
    LibraryOfflineError,
)
from tankobox.application.ports.images import ImageRepositories
from tankobox.application.ports.unit_of_work import UnitOfWork
from tankobox.domain.comic import FileStatus
from tankobox.infrastructure.storage import Storage, StorageStatus, storage_for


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
    uow: UnitOfWork[ImageRepositories], libraries_dir: Path, comic_id: int
) -> ComicRef | None:
    with uow.read() as repos:
        found = repos.comic_files.find(comic_id)
        if found is None:
            return None
        return ComicRef(
            id=found.id,
            library_id=found.library_id,
            disk_path=found.disk_path,
            fingerprint=found.fingerprint,
            page_count=found.page_count or 0,
            size=found.size,
            mtime_ns=found.mtime_ns,
            status=found.status,
            offline=found.offline,
            storage=storage_for(found.library, libraries_dir),
        )


def check_still_there(storage: Storage, disk_path: str) -> None:
    """Raises ``OSError`` if the file can no longer be read at all."""
    source = storage.source(disk_path)
    if source.local_path is not None and source.local_path.is_dir():
        next(source.local_path.iterdir(), None)
        return
    with source.open() as stream:
        stream.read(1)


def storage_error(ref: ComicRef, error: OSError) -> ImageError:
    if error.errno == errno.ENOSPC:
        return DiskFullError()
    if ref.offline or ref.storage.check() is not StorageStatus.OK:
        return LibraryOfflineError()
    return FileUnavailableError()
