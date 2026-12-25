"""Decoding and drawing comic images, and where covers are kept.

A comic's images are untrusted and a small file can hold a huge one, so only page formats are
opened, nothing over the limits is decoded, and large ones are decoded one at a time.
"""

import logging
import os
import tempfile
import threading
from collections.abc import Callable
from contextlib import nullcontext
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from typing import Any

from PIL import Image, ImageFile, ImageOps

from tankobox.infrastructure.archives import (
    AbortedError,
    ComicReader,
    Limits,
    MissingToolError,
    UnreadableComic,
)
from tankobox.infrastructure.jxl import Jxl, is_jxl

log = logging.getLogger(__name__)
# Said once, rather than for every page of every JPEG XL comic.
_missing_logged = False

COVER_SIZE = (300, 450)
_QUALITY = 80
# The most that is decoded for a cover, far below what a page may be: several readers can be
# at work, and each pixel costs a number of bytes while it is drawn.
COVER_MAX_PIXELS = 40_000_000
# Above this an image is decoded only while no other large one is.
LARGE_PIXELS = 16_000_000
_large = threading.Lock()
# Named, so that Pillow never tries one of its other parsers, some of which run programs.
_FORMATS = ("JPEG", "PNG", "WEBP", "GIF", "AVIF", "BMP")
_TRANSPARENT = ("RGBA", "RGBa", "LA", "La", "PA")

# Pillow's own guard against huge images, set to ours: below it, it would warn about pages
# that are allowed.
Image.MAX_IMAGE_PIXELS = Limits().max_pixels


class PageChangedError(UnreadableComic):
    """The page is not the one the comic's fingerprint was made from."""


def make_cover(reader: ComicReader, stopped: Callable[[], bool] = lambda: False) -> bytes:
    """The first page as a WebP within ``COVER_SIZE``, never cropped or enlarged.

    ``stopped`` ends a wait for a decoder, with ``AbortedError``.
    """
    data = reader.read_page(0)
    if not reader.unchanged(0, data):
        raise PageChangedError("the cover's page changed while it was being read")
    if is_jxl(data):
        data = Jxl(stopped).to_png(data, COVER_MAX_PIXELS)
    try:
        with Image.open(BytesIO(data), formats=_FORMATS) as image:
            pixels = image.width * image.height
            if pixels > reader.limits.max_pixels:
                raise UnreadableComic("the cover is too large to draw")
            with _large if pixels > LARGE_PIXELS else nullcontext():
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
    square = (max(COVER_SIZE), max(COVER_SIZE))
    # A JPEG can be decoded smaller from the start, which changes its size.
    image.draft(None, square)
    if image.width * image.height > COVER_MAX_PIXELS:
        raise UnreadableComic("the cover is too large to draw")
    # Shrunk before it is converted or turned, each of which makes another copy.
    small = _resizable(image)
    small.thumbnail(square)
    # ``djxl`` has turned its image and yet says how it was turned, which would do it twice.
    small.info.pop("Raw profile type exif", None)
    cover = _flatten(ImageOps.exif_transpose(small))
    cover.thumbnail(COVER_SIZE)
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

# A page of more pixels than this is served as it is rather than resized here. Each costs
# about ten bytes while it is worked on, and several can be at work.
MAX_RESIZE_PIXELS = COVER_MAX_PIXELS
# The same for formats that are converted to be shown, which past this are a placeholder.
MAX_CONVERT_PIXELS = COVER_MAX_PIXELS
_PAGE_QUALITY = 90
# The most a WebP can be on a side.
_WEBP_SIDE = 16383
# The most libjpeg writes on a side.
_JPEG_SIDE = 65500
# The formats that are changed into another before they are sent.
CONVERTED = ("BMP", "JXL")

MEDIA_TYPES = {
    "JPEG": "image/jpeg",
    # A JPEG with more pictures after the first, which browsers show as a JPEG.
    "MPO": "image/jpeg",
    "PNG": "image/png",
    "WEBP": "image/webp",
    "GIF": "image/gif",
    "AVIF": "image/avif",
}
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

# Made once, so that nothing has to draw text with a font while running.
PLACEHOLDER = (Path(__file__).with_name("placeholder.webp")).read_bytes()
PLACEHOLDER_SIZE = (800, 1200)


@dataclass(frozen=True)
class Served:
    data: bytes
    media_type: str
    # Set when this is the placeholder rather than the page or cover.
    broken: bool = False


@dataclass(frozen=True)
class PageImage:
    """What an image's header says. The size is as shown, after its EXIF orientation."""

    format: str
    width: int
    height: int
    orientation: int
    animated: bool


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


def showable(info: PageImage, max_pixels: int) -> bool:
    """Whether a page is within what may be sent, converted first if it has to be."""
    pixels = info.width * info.height
    return pixels <= max_pixels and (info.format not in CONVERTED or pixels <= MAX_CONVERT_PIXELS)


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
        if pixels > MAX_RESIZE_PIXELS:
            return None
        with _large if pixels > LARGE_PIXELS else nullcontext():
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
        _large if image.width * image.height > LARGE_PIXELS else nullcontext(),
    ):
        image.load()
        # WebP has no sixteen bits of grey, and would clip them.
        ready = _flatten(image) if image.mode.startswith("I") else image
        if max(ready.size) > _WEBP_SIDE:
            return Served(_encode(ready, "PNG"), "image/png")
        return Served(_encode(ready, "WEBP", lossless=True), "image/webp")
