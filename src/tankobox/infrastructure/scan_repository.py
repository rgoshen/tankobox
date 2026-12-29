"""The scanner's reads and writes. Every method works in the caller's transaction.

Comics and fields are changed as ORM rows, which are written at the next query or at the
commit, many to a statement. So the order of the calls matters where paths are unique:
``move_aside`` writes what it changes before it returns.
"""

from collections.abc import Collection, Mapping, Sequence

from sqlalchemy import or_, select, update
from sqlalchemy.orm import Session

from tankobox.application.ports.folders import LibraryLocation
from tankobox.application.ports.scanning import (
    FileContent,
    KnownRecord,
    Metadata,
    PlaceholderRule,
    ScannedLibrary,
    StoredComic,
)
from tankobox.domain.comic import FileStatus, LibraryStatus, LibraryType, Source
from tankobox.domain.merge import FieldValue
from tankobox.domain.scan_plan import KnownComic
from tankobox.infrastructure.tables import Comic, ComicField, ComicRead, Library, ReadingProgress

# Rows to a query, well under SQLite's limit on parameters.
_CHUNK = 500


def _set_content(comic: Comic, content: FileContent) -> None:
    comic.relative_path = content.relative_path
    comic.disk_path = content.disk_path
    comic.format = content.format
    comic.size = content.size
    comic.mtime_ns = content.mtime_ns
    comic.page_count = content.page_count
    comic.fingerprint = content.fingerprint
    comic.file_status = content.status
    comic.status_reason = content.status_reason


def _values(rows: Mapping[str, ComicField]) -> dict[str, FieldValue]:
    return {name: FieldValue(row.value, row.source, row.locked) for name, row in rows.items()}


class SqliteScans:
    def __init__(self, session: Session) -> None:
        self._session = session
        # The session forgets a row that nothing refers to, and would ask for it again.
        self._libraries: dict[int, Library] = {}
        self._comics: dict[int, Comic] = {}
        # Each loaded comic's rows of fields, by name.
        self._fields: dict[int, dict[str, ComicField]] = {}

    def fingerprints(self) -> set[str]:
        found = self._session.scalars(
            select(Comic.fingerprint).where(Comic.fingerprint.is_not(None)).distinct()
        )
        return {fingerprint for fingerprint in found if fingerprint is not None}

    def library_ids(self) -> list[int]:
        return list(self._session.scalars(select(Library.id).order_by(Library.id)))

    def library(self, library_id: int) -> ScannedLibrary | None:
        row = self._session.get(Library, library_id)
        if row is None:
            return None
        self._libraries[library_id] = row
        return ScannedLibrary(
            row.name,
            row.type,
            LibraryLocation(row.location, row.root_path),
            row.unread_files,
            row.waiting_ids,
            row.approved_ids,
            row.just_moved,
        )

    def set_status(self, library_id: int, status: LibraryStatus) -> None:
        self._session.get_one(Library, library_id).status = status

    def known(self, library_id: int) -> list[KnownRecord]:
        query = select(
            Comic.id,
            Comic.relative_path,
            Comic.disk_path,
            Comic.size,
            Comic.mtime_ns,
            Comic.file_status,
            Comic.fingerprint,
            Comic.filename_type,
        ).where(Comic.library_id == library_id)
        return [KnownRecord(KnownComic(*row[:6]), *row[6:]) for row in self._session.execute(query)]

    def record_disk_names(self, names: Mapping[int, str]) -> None:
        if names:
            rows = [{"id": comic_id, "disk_path": name} for comic_id, name in names.items()]
            self._session.execute(update(Comic), rows)

    def typed_otherwise(self, library_id: int, type: LibraryType) -> list[int]:
        query = select(Comic.id).where(
            Comic.library_id == library_id,
            or_(Comic.filename_type.is_(None), Comic.filename_type != type),
        )
        return list(self._session.scalars(query))

    def _field_rows(self, comic_ids: Sequence[int]) -> dict[int, dict[str, ComicField]]:
        found: dict[int, dict[str, ComicField]] = {}
        for start in range(0, len(comic_ids), _CHUNK):
            chunk = comic_ids[start : start + _CHUNK]
            for row in self._session.scalars(
                select(ComicField).where(ComicField.comic_id.in_(chunk))
            ):
                found.setdefault(row.comic_id, {})[row.name] = row
        return found

    def fields(self, comic_ids: Sequence[int]) -> dict[int, dict[str, FieldValue]]:
        return {comic_id: _values(rows) for comic_id, rows in self._field_rows(comic_ids).items()}

    def _comic_rows(self, comic_ids: Sequence[int]) -> dict[int, Comic]:
        found: dict[int, Comic] = {}
        for start in range(0, len(comic_ids), _CHUNK):
            query = select(Comic).where(Comic.id.in_(comic_ids[start : start + _CHUNK]))
            found |= {comic.id: comic for comic in self._session.scalars(query)}
        self._comics |= found
        return found

    def comics(self, comic_ids: Sequence[int]) -> dict[int, StoredComic]:
        rows = self._comic_rows(comic_ids)
        fields = self._field_rows(comic_ids)
        self._fields |= {comic_id: fields.get(comic_id, {}) for comic_id in rows}
        return {
            comic.id: StoredComic(
                comic.id,
                comic.relative_path,
                comic.fingerprint,
                comic.filename_type,
                _values(self._fields[comic.id]),
            )
            for comic in rows.values()
        }

    def existing(self, comic_ids: Sequence[int]) -> set[int]:
        found: set[int] = set()
        for start in range(0, len(comic_ids), _CHUNK):
            query = select(Comic.id).where(Comic.id.in_(comic_ids[start : start + _CHUNK]))
            found.update(self._session.scalars(query))
        return found

    def add(self, library_id: int, content: FileContent) -> int:
        comic = Comic(library_id=library_id)
        _set_content(comic, content)
        self._session.add(comic)
        self._session.flush()
        self._comics[comic.id] = comic
        self._fields[comic.id] = {}
        return comic.id

    def add_many(self, library_id: int, contents: Sequence[FileContent]) -> list[int]:
        comics = []
        for content in contents:
            comic = Comic(library_id=library_id)
            _set_content(comic, content)
            self._session.add(comic)
            comics.append(comic)
        self._session.flush()
        ids = []
        for comic in comics:
            self._comics[comic.id] = comic
            self._fields[comic.id] = {}
            ids.append(comic.id)
        return ids

    def replace_content(self, comic_id: int, content: FileContent) -> None:
        _set_content(self._comics[comic_id], content)

    def mark_damaged(
        self, comic_id: int, disk_path: str, size: int, mtime_ns: int, reason: str
    ) -> None:
        comic = self._comics[comic_id]
        comic.disk_path = disk_path
        comic.size, comic.mtime_ns = size, mtime_ns
        comic.file_status, comic.status_reason = FileStatus.UNREADABLE, reason

    def describe(self, comic_id: int, metadata: Metadata) -> None:
        comic = self._comics[comic_id]
        # Let go of here, so that rows that are not changing don't pile up over 20,000 comics.
        by_name = self._fields.pop(comic_id)
        for name, row in by_name.items():
            if name not in metadata.fields:
                self._session.delete(row)
        for name, value in metadata.fields.items():
            kept = by_name.get(name)
            if kept is None:
                kept = ComicField(comic_id=comic_id, name=name)
                self._session.add(kept)
            kept.value, kept.source, kept.locked = value.value, value.source, value.locked
        comic.filename_type = metadata.filename_type
        comic.series_sort, comic.volume_sort = metadata.series_sort, metadata.volume_sort
        comic.number_sort, comic.title_sort = metadata.number_sort, metadata.title_sort

    def move_aside(self, comic_ids: Sequence[int], placeholder: PlaceholderRule) -> None:
        for comic in self._comic_rows(comic_ids).values():
            comic.relative_path = comic.disk_path = placeholder(comic.id, comic.relative_path)
        self._session.flush()

    def remove(self, comic_id: int) -> None:
        comic = self._session.get(Comic, comic_id)
        if comic is not None:
            self._session.delete(comic)

    def with_progress_or_values_from(
        self, comic_ids: Sequence[int], sources: Collection[Source]
    ) -> set[int]:
        found: set[int] = set()
        for start in range(0, len(comic_ids), _CHUNK):
            chunk = comic_ids[start : start + _CHUNK]
            found.update(
                self._session.scalars(
                    select(ReadingProgress.comic_id).where(ReadingProgress.comic_id.in_(chunk))
                )
            )
            found.update(
                self._session.scalars(
                    select(ComicRead.comic_id).where(ComicRead.comic_id.in_(chunk))
                )
            )
            found.update(
                self._session.scalars(
                    select(ComicField.comic_id).where(
                        ComicField.comic_id.in_(chunk), ComicField.source.in_(sources)
                    )
                )
            )
        return found

    def mark_missing(self, comic_ids: Sequence[int]) -> None:
        for start in range(0, len(comic_ids), _CHUNK):
            self._session.execute(
                update(Comic)
                .where(Comic.id.in_(comic_ids[start : start + _CHUNK]))
                .values(file_status=FileStatus.MISSING, status_reason=None)
            )

    def record_scan(
        self,
        library_id: int,
        waiting: list[int],
        unread: Mapping[str, list[int]],
        *,
        settled: bool,
        kept: Sequence[int],
    ) -> None:
        library = self._session.get_one(Library, library_id)
        library.waiting_ids, library.pending_missing = waiting, len(waiting)
        if settled or not library.just_moved:
            library.approved_ids = []
        else:
            library.approved_ids = list(kept)
        library.unread_files = dict(unread)
        if settled:
            library.just_moved = False
