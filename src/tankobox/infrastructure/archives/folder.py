"""A folder of images read as one comic. Only its own files, and never through a link."""

import os
from pathlib import Path

from tankobox.application.ports.comics import Limits
from tankobox.domain.comic import ComicFormat
from tankobox.domain.pages import page_entries
from tankobox.infrastructure.archives.base import CHUNK, ArchiveReader, Entry


class FolderReader(ArchiveReader):
    format = ComicFormat.FOLDER

    def __init__(self, path: Path, limits: Limits) -> None:
        super().__init__(limits)
        with self._translated(), os.scandir(path) as found:
            files = {item.name: item for item in found if item.is_file(follow_symlinks=False)}
            self._check_count(len(files))
            # Other files are not part of the comic, however big they are.
            wanted = set(page_entries(files)) | {n for n in files if n.lower() == "comicinfo.xml"}
            self._set_entries(
                [
                    Entry(name, files[name].stat(follow_symlinks=False).st_size, None, path / name)
                    for name in sorted(wanted)
                ]
            )

    def _read(self, entry: Entry, limit: int) -> bytes:
        assert isinstance(entry.key, Path)
        descriptor = os.open(entry.key, os.O_RDONLY | os.O_NOFOLLOW)
        with os.fdopen(descriptor, "rb") as file:
            return self._join(iter(lambda: file.read(CHUNK), b""), limit)
