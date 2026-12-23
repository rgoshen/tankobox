"""Covers. A comic's images are untrusted and a small file can hold a huge one, so only page
formats are opened, nothing over ``COVER_MAX_PIXELS`` is decoded, and large ones are decoded
one at a time.
"""

import os
import tempfile
import threading
from contextlib import nullcontext
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageFile, ImageOps

from tankobox.infrastructure.archives import ComicReader, Limits, UnreadableComic

COVER_SIZE = (300, 450)
_QUALITY = 80
# The most that is decoded for a cover, far below what a page may be: several readers can be
# at work, and each pixel costs a number of bytes while it is drawn.
COVER_MAX_PIXELS = 40_000_000
# Above this an image is decoded only while no other large one is.
_LARGE_PIXELS = 16_000_000
_large = threading.Lock()
# Named, so that Pillow never tries one of its other parsers, some of which run programs.
_FORMATS = ("JPEG", "PNG", "WEBP", "GIF", "AVIF", "BMP")
_TRANSPARENT = ("RGBA", "RGBa", "LA", "La", "PA")

# Pillow's own guard against huge images, set to ours: below it, it would warn about pages
# that are allowed.
Image.MAX_IMAGE_PIXELS = Limits().max_pixels


def make_cover(reader: ComicReader) -> bytes:
    """The first page as a WebP within ``COVER_SIZE``, never cropped or enlarged."""
    data = reader.read_page(0)
    with Image.open(BytesIO(data), formats=_FORMATS) as image:
        pixels = image.width * image.height
        if pixels > reader.limits.max_pixels:
            raise UnreadableComic("the cover is too large to draw")
        with _large if pixels > _LARGE_PIXELS else nullcontext():
            cover = _draw(image)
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
