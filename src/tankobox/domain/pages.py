"""Which files in a comic are pages, and the order they are read in."""

import re
import unicodedata
from collections.abc import Iterable

IMAGE_TYPES = frozenset({"jpg", "jpeg", "png", "webp", "gif", "avif", "jxl", "bmp"})

_DIGITS = re.compile(r"([0-9]+)")

# Full-width characters, the ideographic space and underscores, each mapped to one plain character,
# so a position found in the plain text is the same position in the original.
_PLAIN = str.maketrans(
    {code: code - 0xFEE0 for code in range(0xFF01, 0xFF5F)} | {0x3000: " ", ord("_"): " "}
)


def plain(text: str) -> str:
    """``text`` with full-width forms narrowed and underscores as spaces, at the same length."""
    return text.translate(_PLAIN)


def split_name(name: str) -> list[str]:
    """The folders and file name in ``name``. Archivers on Windows may use backslashes."""
    return name.replace("\\", "/").split("/")


def _is_page(name: str) -> bool:
    parts = split_name(name)
    if any(part == "__MACOSX" or part.startswith(".") for part in parts):
        return False
    _, dot, extension = parts[-1].rpartition(".")
    return bool(dot) and extension.lower() in IMAGE_TYPES


def _natural(part: str) -> list[tuple[int, str]]:
    # Splitting on digit runs puts text at even positions and digits at odd ones. Digits compare by
    # length and then spelling, which is numeric order without converting a run of any length.
    pieces = _DIGITS.split(plain(_nfc(part)).casefold())
    return [
        (len(digits := piece.lstrip("0")), digits) if index % 2 else (0, piece)
        for index, piece in enumerate(pieces)
    ]


def _nfc(text: str) -> str:
    # macOS stores accented and kana characters decomposed, which must not change the order.
    return unicodedata.normalize("NFC", text)


def _order(name: str) -> list[tuple[list[tuple[int, str]], list[tuple[int, str]], str]]:
    *folders, file = split_name(name)
    stem, _, extension = file.rpartition(".")
    # A folder's own spelling keeps "ch1" and "ch01" apart. The extension is compared after the
    # stem, so that "p1" comes before "p1.5".
    return [(_natural(folder), [], _nfc(folder)) for folder in folders] + [
        (_natural(stem), _natural(extension), "")
    ]


def page_entries(names: Iterable[str]) -> list[str]:
    """The images in ``names``, in reading order and spelled as they were given."""
    return sorted(filter(_is_page, names), key=lambda name: (_order(name), _nfc(name), name))
