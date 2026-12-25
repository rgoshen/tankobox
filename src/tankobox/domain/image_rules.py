"""What is drawn of a comic's images: how large, and in which formats they are sent."""

from dataclasses import dataclass

COVER_SIZE = (300, 450)
# The most that is decoded for a cover, far below what a page may be: several readers can be
# at work, and each pixel costs a number of bytes while it is drawn.
COVER_MAX_PIXELS = 40_000_000
# Above this an image is decoded only while no other large one is.
LARGE_PIXELS = 16_000_000
# A page of more pixels than this is served as it is rather than resized here. Each costs
# about ten bytes while it is worked on, and several can be at work.
MAX_RESIZE_PIXELS = COVER_MAX_PIXELS
# The same for formats that are converted to be shown, which past this are a placeholder.
MAX_CONVERT_PIXELS = COVER_MAX_PIXELS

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


def showable(info: PageImage, max_pixels: int) -> bool:
    """Whether a page is within what may be sent, converted first if it has to be."""
    pixels = info.width * info.height
    return pixels <= max_pixels and (info.format not in CONVERTED or pixels <= MAX_CONVERT_PIXELS)
