"""Listing the comics in a library: comic files, and folders of images that are comics."""

import hashlib
import unicodedata
from collections import defaultdict
from collections.abc import Callable, Iterator

from tankobox.application.ports.storage import DiskFile, Skipped, Storage
from tankobox.domain.comic import ComicFormat
from tankobox.domain.pages import page_entries

FORMATS = {
    "cbz": ComicFormat.CBZ,
    "zip": ComicFormat.CBZ,
    "cbr": ComicFormat.CBR,
    "rar": ComicFormat.CBR,
    "cb7": ComicFormat.CB7,
    "7z": ComicFormat.CB7,
    "pdf": ComicFormat.PDF,
}
_MIN_FOLDER_PAGES = 3


def extension(path: str) -> str:
    _, dot, extension = path.rpartition(".")
    return extension.lower() if dot else ""


def _signature(files: list[tuple[str, DiskFile]]) -> int:
    """A number that changes when any of the files does, for a folder's modified time."""
    text = "".join(f"{name}\0{file.size}\0{file.mtime_ns}\0" for name, file in sorted(files))
    # 63 bits, to fit the database's integer.
    return int.from_bytes(hashlib.sha256(text.encode()).digest()[:8]) >> 1


def nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


def find_comics(
    storage: Storage, skipped: Callable[[Skipped], None] | None = None
) -> Iterator[DiskFile]:
    """Every comic in the library: comic files, and folders that are comics.

    A folder is one when it directly holds at least three images and no comic files, and no
    folder below it has images. The library folder itself never is. A folder's size is that of
    its images, and its modified time a signature of them, not a time.

    Lists the whole library before giving the first comic, so nothing is held open while the
    caller reads. Raises ``StorageUnavailable`` if any of it can't be listed.
    """
    folders: defaultdict[str, list[tuple[str, DiskFile]]] = defaultdict(list)
    for file in storage.walk(skipped):
        folder, _, name = file.disk_path.rpartition("/")
        folders[folder].append((name, file))
    pages = {folder: set(page_entries(n for n, _ in files)) for folder, files in folders.items()}
    above_images: set[str] = set()
    for folder, images in pages.items():
        while images and folder:
            folder = folder.rpartition("/")[0]
            above_images.add(folder)
    listed: set[str] = set()
    for folder, files in folders.items():
        comics = [file for name, file in files if extension(name) in FORMATS]
        many = len(pages[folder]) >= _MIN_FOLDER_PAGES
        if folder and not comics and many and folder not in above_images:
            parts = [
                (name, file)
                for name, file in files
                if name in pages[folder] or name.lower() == "comicinfo.xml"
            ]
            size = sum(file.size for _, file in parts)
            comics = [DiskFile(nfc(folder), folder, size, _signature(parts))]
        for comic in comics:
            if comic.relative_path not in listed:
                listed.add(comic.relative_path)
                yield comic
            elif skipped is not None:
                skipped(
                    Skipped(
                        comic.disk_path,
                        "Another comic has the same name, written with different Unicode"
                        " characters. Rename one of them.",
                    )
                )
