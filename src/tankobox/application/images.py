"""Covers. A comic's images are untrusted, so only page formats are opened, and only up to
``Limits.max_pixels``.
"""

import os
import tempfile
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps

from tankobox.infrastructure.archives import ComicReader, Limits, UnreadableComic

COVER_SIZE = (300, 450)
_QUALITY = 80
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
        if image.width * image.height > reader.limits.max_pixels:
            raise UnreadableComic("the cover is too large to draw")
        # A JPEG can be decoded smaller from the start. Square, as it may yet be turned.
        image.draft(None, (max(COVER_SIZE), max(COVER_SIZE)))
        cover = _flatten(ImageOps.exif_transpose(image))
    cover.thumbnail(COVER_SIZE)
    buffer = BytesIO()
    cover.save(buffer, "WEBP", quality=_QUALITY)
    return buffer.getvalue()


def _flatten(image: Image.Image) -> Image.Image:
    """``image`` in RGB, with anything transparent on white."""
    if image.mode == "I" or image.mode.startswith("I;16"):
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
