"""Decoding and drawing comic images, and where covers are kept.

A comic's images are untrusted and a small file can hold a huge one, so only page formats are
opened, nothing over the limits is decoded, and large ones are decoded one at a time.
"""

import logging
import os
import re
import tempfile
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager, nullcontext, suppress
from io import BytesIO
from pathlib import Path
from typing import Any

import PIL
from PIL import Image, ImageFile, ImageOps

from tankobox.application.ports.comics import (
    AbortedError,
    Limits,
    MissingToolError,
    PageChangedError,
    UnreadableComic,
)
from tankobox.application.ports.images import CoverSource
from tankobox.domain import image_rules
from tankobox.domain.image_rules import PageImage, Served
from tankobox.infrastructure.config_access import closed_folder, not_writable
from tankobox.infrastructure.jxl import Jxl, is_jxl, version

log = logging.getLogger(__name__)
# Said once, rather than for every page of every JPEG XL comic.
_missing_logged = False

_QUALITY = 80
# Raise the number when the drawing here improves.
_DRAWING = 3
_large = threading.Lock()
# Named, so that Pillow never tries one of its other parsers, some of which run programs.
_FORMATS = ("JPEG", "PNG", "WEBP", "GIF", "AVIF", "BMP")
_TRANSPARENT = ("RGBA", "RGBa", "LA", "La", "PA")

# Pillow's own guard against huge images, set to ours: below it, it would warn about pages
# that are allowed.
Image.MAX_IMAGE_PIXELS = Limits().max_pixels


def decoder() -> str:
    """Noted with a cover that could not be drawn."""
    return f"pillow-{PIL.__version__}-{_DRAWING}+djxl-{version()}"


def make_cover(reader: CoverSource, stopped: Callable[[], bool] = lambda: False) -> bytes:
    """The first page as a WebP within ``COVER_SIZE``, never cropped or enlarged.

    ``stopped`` ends a wait for a decoder, with ``AbortedError``.
    """
    data = reader.read_page(0)
    if not reader.unchanged(0, data):
        raise PageChangedError("the cover's page changed while it was being read")
    if is_jxl(data):
        data = Jxl(stopped).to_png(data, image_rules.COVER_MAX_PIXELS)
    try:
        with Image.open(BytesIO(data), formats=_FORMATS) as image:
            pixels = image.width * image.height
            if pixels > reader.limits.max_pixels:
                raise UnreadableComic("the cover is too large to draw")
            with _large if pixels > image_rules.LARGE_PIXELS else nullcontext():
                cover = _draw(image)
    except OSError, MemoryError, UnreadableComic:
        raise
    except Exception as error:
        # Pillow's parsers raise all sorts on a damaged file.
        raise UnreadableComic("the cover can't be drawn") from error
    buffer = BytesIO()
    cover.save(buffer, "WEBP", quality=_QUALITY)
    return buffer.getvalue()


def _draw(image: ImageFile.ImageFile) -> Image.Image:
    # Square, as it may yet be turned.
    square = (max(image_rules.COVER_SIZE), max(image_rules.COVER_SIZE))
    # A JPEG can be decoded smaller from the start, which changes its size.
    image.draft(None, square)
    if image.width * image.height > image_rules.COVER_MAX_PIXELS:
        raise UnreadableComic("the cover is too large to draw")
    # Shrunk before it is converted or turned, each of which makes another copy.
    small = _resizable(image)
    small.thumbnail(square)
    # ``djxl`` has turned its image and yet says how it was turned, which would do it twice.
    small.info.pop("Raw profile type exif", None)
    cover = _flatten(ImageOps.exif_transpose(small))
    cover.thumbnail(image_rules.COVER_SIZE)
    return cover


def _resizable(image: Image.Image) -> Image.Image:
    """``image``, converted first only if resizing it as it is would spoil it."""
    if image.mode == "P":
        return image.convert("RGBA" if "transparency" in image.info else "RGB")
    if image.mode == "1":
        return image.convert("L")
    if image.mode.startswith("I;16"):
        return image.convert("I")
    if "transparency" in image.info:
        # One colour stands for transparent, and resizing would blend it away.
        return image.convert("RGBA")
    return image


def _flatten(image: Image.Image) -> Image.Image:
    """``image`` in RGB, with anything transparent on white."""
    if image.mode == "I":
        # Converting straight to 8 bits would clip nearly everything to white.
        return image.convert("I").point(lambda value: value * (1 / 256)).convert("RGB")
    if image.mode in _TRANSPARENT or "transparency" in image.info:
        rgba = image.convert("RGBA")
        paper = Image.new("RGB", rgba.size, "white")
        paper.paste(rgba, mask=rgba.getchannel("A"))
        return paper
    return image.convert("RGB")


# What a cover, or the note of one that failed, can be called, and the folder it is in.
_COVER_FOLDER = re.compile(r"[0-9a-f]{2}")
_COVER_NAME = re.compile(r"(?P<version>v[0-9]+)-(?P<digest>[0-9a-f]{64})\.(?:webp|failed)")
# What either is called while it is being written: the names ``mkstemp`` makes here.
_PART_NAME = re.compile(r"tmp[a-z0-9_]{8}\.tmp")
_NO_LINK = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW


def cover_path(config_dir: Path, fingerprint: str) -> Path:
    """Where the cover of comics with this fingerprint is kept."""
    version, _, digest = fingerprint.partition(":")
    return config_dir / "thumbnails" / digest[:2] / f"{version}-{digest}.webp"


def save_cover(config_dir: Path, fingerprint: str, webp: bytes) -> Path:
    """Writes the cover in one step, so that it is never seen half written."""
    path = cover_path(config_dir, fingerprint)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    part = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as file:
            file.write(webp)
        part.replace(path)
    finally:
        part.unlink(missing_ok=True)
    return path


# Pages

_PAGE_QUALITY = 90
# The most a WebP can be on a side.
_WEBP_SIDE = 16383
# The most libjpeg writes on a side.
_JPEG_SIDE = 65500
_ORIENTATION = 0x0112
_TURNS = {
    2: Image.Transpose.FLIP_LEFT_RIGHT,
    3: Image.Transpose.ROTATE_180,
    4: Image.Transpose.FLIP_TOP_BOTTOM,
    5: Image.Transpose.TRANSPOSE,
    6: Image.Transpose.ROTATE_270,
    7: Image.Transpose.TRANSVERSE,
    8: Image.Transpose.ROTATE_90,
}
# The orientations that swap width and height.
_SIDEWAYS = (5, 6, 7, 8)


def probe(data: bytes, jxl: Jxl) -> PageImage | None:
    """Reads the header only. None if it is not an image that can be shown."""
    if is_jxl(data):
        return _probe_jxl(data, jxl)
    try:
        with Image.open(BytesIO(data), formats=_FORMATS) as image:
            orientation = 1
            # Asking a PNG that has none in its header would decode the whole image.
            if image.format != "PNG" or "exif" in image.info:
                orientation = image.getexif().get(_ORIENTATION, 1)
            width, height = image.size
            if orientation in _SIDEWAYS:
                width, height = height, width
            # The further pictures in an MPO are not frames of an animation.
            animated = bool(getattr(image, "is_animated", False)) and image.format != "MPO"
            assert image.format is not None
            return PageImage(image.format, width, height, orientation, animated)
    except Exception:
        return None


def _probe_jxl(data: bytes, jxl: Jxl) -> PageImage | None:
    global _missing_logged
    try:
        header = jxl.header(data)
    except AbortedError:
        raise
    except MissingToolError as error:
        if not _missing_logged:
            _missing_logged = True
            log.warning("JPEG XL pages are shown as placeholders: %s", error)
        return None
    except Exception as error:
        log.info("a JPEG XL page is not shown: %s", error, exc_info=True)
        return None
    return PageImage("JXL", header.width, header.height, 1, False)


def _encode(image: Image.Image, format: str, **options: Any) -> bytes:
    buffer = BytesIO()
    image.save(buffer, format, **options)
    return buffer.getvalue()


def resize(data: bytes, info: PageImage, width: int) -> bytes | None:
    """The image as a JPEG ``width`` wide, which must be narrower than it is.

    Lanczos keeps line art and screen tones sharper than the other filters, and shrinks in one
    pass with ``reducing_gap``, whose first cheap step is not visible. Colour keeps its full
    resolution (no chroma subsampling), so that coloured lines don't bleed. JPEG encodes many
    times faster than WebP.

    None if the image is too large to decode here, or too tall a strip for a JPEG.
    """
    size = (width, max(1, round(info.height * width / info.width)))
    if max(size) > _JPEG_SIDE:
        return None
    # As stored, which is turned only after it has shrunk.
    stored = size[::-1] if info.orientation in _SIDEWAYS else size
    with Image.open(BytesIO(data), formats=_FORMATS) as image:
        image.draft(None, stored)
        pixels = image.width * image.height
        if pixels > image_rules.MAX_RESIZE_PIXELS:
            return None
        with _large if pixels > image_rules.LARGE_PIXELS else nullcontext():
            profile = image.info.get("icc_profile") if image.mode in ("RGB", "L") else None
            small = _resizable(image).resize(stored, Image.Resampling.LANCZOS, reducing_gap=3.0)
            if info.orientation in _TURNS:
                small = small.transpose(_TURNS[info.orientation])
            if small.mode != "L":
                small = _flatten(small)
    return _encode(small, "JPEG", quality=_PAGE_QUALITY, subsampling=0, icc_profile=profile)


def convert(data: bytes) -> Served:
    """A format browsers may not show, losslessly in one they do."""
    with (
        Image.open(BytesIO(data), formats=_FORMATS) as image,
        _large if image.width * image.height > image_rules.LARGE_PIXELS else nullcontext(),
    ):
        image.load()
        # WebP has no sixteen bits of grey, and would clip them.
        ready = _flatten(image) if image.mode.startswith("I") else image
        if max(ready.size) > _WEBP_SIDE:
            return Served(_encode(ready, "PNG"), "image/png")
        return Served(_encode(ready, "WEBP", lossless=True), "image/webp")


# Behind the application's ports. Each method calls the function of the same name.


@contextmanager
def _opened(path: Path | str, dir_fd: int | None = None) -> Iterator[int]:
    """A folder, opened only if it is not itself a link."""
    folder = os.open(path, _NO_LINK, dir_fd=dir_fd)
    try:
        yield folder
    finally:
        os.close(folder)


def _cover_folders(thumbnails: int) -> list[str]:
    with os.scandir(thumbnails) as entries:
        return sorted(
            entry.name
            for entry in entries
            if _COVER_FOLDER.fullmatch(entry.name) and entry.is_dir(follow_symlinks=False)
        )


def _remove_parts(folder: int, path: Path) -> int:
    """Removes what is half written in the open ``folder``, and says how many."""
    with os.scandir(folder) as entries:
        parts = [
            entry.name
            for entry in entries
            if _PART_NAME.fullmatch(entry.name) and entry.is_file(follow_symlinks=False)
        ]
    removed = 0
    for name in parts:
        try:
            os.unlink(name, dir_fd=folder)
            removed += 1
        except FileNotFoundError:
            pass
        except OSError as error:
            log.warning("a half-written cover in %s could not be removed: %s", path, error)
    return removed


def _covers_in(folder: os.DirEntry[str]) -> Iterator[str]:
    """The fingerprints of what is kept in one folder of covers."""
    if not folder.is_dir(follow_symlinks=False):
        return
    with os.scandir(folder.path) as files:
        for file in files:
            name = _COVER_NAME.fullmatch(file.name)
            if (
                name
                and name["digest"].startswith(folder.name)
                and file.is_file(follow_symlinks=False)
            ):
                yield f"{name['version']}:{name['digest']}"


class CoverFiles:
    """The covers kept below ``config_dir``."""

    def __init__(self, config_dir: Path) -> None:
        self._config_dir = config_dir

    def path(self, fingerprint: str) -> Path:
        return cover_path(self._config_dir, fingerprint)

    def save(self, fingerprint: str, webp: bytes) -> Path:
        return save_cover(self._config_dir, fingerprint, webp)

    def read(self, fingerprint: str) -> bytes | None:
        try:
            return self.path(fingerprint).read_bytes()
        except FileNotFoundError, PermissionError:
            return None

    def can_save(self, fingerprint: str) -> bool:
        return closed_folder(self.path(fingerprint).parent) is None

    def stored(self) -> list[str]:
        thumbnails = self._config_dir / "thumbnails"
        # A link could lead to files that are not Tankobox's.
        if thumbnails.is_symlink() or not thumbnails.is_dir():
            return []
        found: set[str] = set()
        with os.scandir(thumbnails) as folders:
            for folder in folders:
                if not _COVER_FOLDER.fullmatch(folder.name):
                    continue
                try:
                    found.update(_covers_in(folder))
                except OSError as error:
                    log.warning("a folder of covers could not be read: %s", error)
        return sorted(found)

    def remove(self, fingerprint: str) -> None:
        """Removes from the very folders that were opened without following a link, so that one
        put in their place meanwhile can't lead the removal outside the covers. Raises
        ``OSError`` if either is now a link.
        """
        cover = self.path(fingerprint)
        try:
            with (
                _opened(cover.parent.parent) as thumbnails,
                _opened(cover.parent.name, thumbnails) as folder,
            ):
                for name in (cover.name, cover.with_suffix(".failed").name):
                    with suppress(FileNotFoundError):
                        os.unlink(name, dir_fd=folder)
        except FileNotFoundError:
            return

    def tidy_at_start(self) -> None:
        """Removes the covers and notes that a killed process left half written, and names in
        one line of the log the folders that can't be written to.

        Nothing else may be writing covers, as theirs would be taken for one of those: the
        worker does this before its lanes start.
        """
        thumbnails = self._config_dir / "thumbnails"
        closed = {top} if (top := closed_folder(thumbnails)) else set()
        removed = 0
        try:
            with _opened(thumbnails) as listing:
                for name in _cover_folders(listing):
                    path = thumbnails / name
                    if closed_folder(path) == path:
                        closed.add(path)
                        continue
                    try:
                        with _opened(name, listing) as folder:
                            removed += _remove_parts(folder, path)
                    except PermissionError:
                        closed.add(path)
                    except OSError as error:
                        log.warning(
                            "half-written covers in %s could not be removed: %s", path, error
                        )
        except FileNotFoundError:
            pass
        except PermissionError:
            closed.add(thumbnails)
        except OSError as error:
            if thumbnails.is_symlink():
                log.warning(
                    "%s is a link, so half-written covers there are not removed. Covers are"
                    " still saved through it.",
                    thumbnails,
                )
            else:
                log.warning("half-written covers could not be removed: %s", error)
        if removed:
            log.info("unfinished covers removed: %d", removed)
        if closed:
            log.warning(not_writable("covers", closed))


class PillowDrawing:
    """``jxl`` reads the headers of JPEG XL images, which Pillow can't."""

    def __init__(self, jxl: Jxl) -> None:
        self._jxl = jxl

    def make_cover(self, reader: CoverSource, stopped: Callable[[], bool] = lambda: False) -> bytes:
        return make_cover(reader, stopped)

    def probe(self, data: bytes) -> PageImage | None:
        return probe(data, self._jxl)

    def resize(self, data: bytes, info: PageImage, width: int) -> bytes | None:
        return resize(data, info, width)

    def convert(self, data: bytes) -> Served:
        return convert(data)

    def decoder(self) -> str:
        return decoder()
