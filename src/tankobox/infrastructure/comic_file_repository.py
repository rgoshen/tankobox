"""Comics' files. Every method works in the caller's transaction."""

from sqlalchemy.orm import Session

from tankobox.application.ports.folders import LibraryLocation
from tankobox.application.ports.images import ComicFile
from tankobox.domain.comic import LibraryStatus
from tankobox.infrastructure.tables import Comic, Library


class SqliteComicFiles:
    def __init__(self, session: Session) -> None:
        self._session = session

    def find(self, comic_id: int) -> ComicFile | None:
        comic = self._session.get(Comic, comic_id)
        if comic is None:
            return None
        library = self._session.get_one(Library, comic.library_id)
        return ComicFile(
            id=comic.id,
            library_id=library.id,
            disk_path=comic.disk_path,
            fingerprint=comic.fingerprint,
            page_count=comic.page_count,
            size=comic.size,
            mtime_ns=comic.mtime_ns,
            status=comic.file_status,
            offline=library.status is LibraryStatus.OFFLINE,
            library=LibraryLocation(library.location, library.root_path),
        )
