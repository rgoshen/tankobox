"""The file behind a comic whose images are asked for."""

import errno
from dataclasses import dataclass
from pathlib import Path

from sqlalchemy.orm import Session, sessionmaker

from tankobox.application.image_errors import (
    DiskFullError,
    FileUnavailableError,
    ImageError,
    LibraryOfflineError,
)
from tankobox.domain.comic import FileStatus, LibraryStatus
from tankobox.infrastructure.storage import Storage, StorageStatus, storage_for
from tankobox.infrastructure.tables import Comic, Library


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
