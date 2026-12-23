"""What of a comic is searched and sorted, and what a search asks for.

Both sides are folded the same way, so case, accents and width never matter.

Japanese, Chinese and Korean are written without spaces, or with words that can't be told apart
for searching, so their runs of characters are matched anywhere in a text, by another index from
the one for words.
"""

import re
import unicodedata
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from tankobox.domain.comic import LibraryType
from tankobox.domain.filename import number_sort_key

ReadingDirection = Literal["ltr", "rtl"]
# What is indexed for a comic: see ``search_document``.
Document = tuple[dict[str, str], str]

# The path the scanner gives a comic whose own went to another: see ``scanning``.
_NO_FILE = re.compile(r"\A/[0-9]+/")
# Accents on Latin, Greek and Cyrillic letters. The voiced marks of kana are not among them.
_ACCENTS = re.compile(r"[\u0300-\u036f\u1ab0-\u1aff\u1dc0-\u1dff\u20d0-\u20ff\ufe20-\ufe2f]")
# Hangul, bopomofo, kana without the middle dot, and ideographs.
_UNSPACED = re.compile(
    r"([\u1100-\u11ff\u3005-\u3007\u3041-\u309f\u30a1-\u30fa\u30fc-\u312f\u3130-\u318f"
    r"\u31a0-\u31bf\u31f0-\u31ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\uf900-\ufaff"
    r"\U00020000-\U0003ffff]+)"
)
_DIGITS = re.compile(r"[0-9]+")

# The columns of the word index, and the fields that go into each.
_COLUMNS = {
    "series": ("Series",),
    "title": ("Title",),
    "number": ("Number",),
    "publisher": ("Publisher", "Imprint"),
    "creators": (
        "Writer",
        "Penciller",
        "Inker",
        "Colorist",
        "Letterer",
        "CoverArtist",
        "Editor",
        "Translator",
    ),
    "characters": ("Characters", "Teams", "MainCharacterOrTeam"),
    "tags": ("Tags", "Genre"),
}
SEARCH_COLUMNS = (*_COLUMNS, "filename")
SEARCHED_FIELDS = tuple(name for names in _COLUMNS.values() for name in names)


@dataclass(frozen=True)
class Terms:
    """Every one of these must be found: ``words`` as prefixes, ``unspaced`` anywhere."""

    words: tuple[str, ...] = ()
    unspaced: tuple[str, ...] = ()


def fold(text: str) -> str:
    """``text`` with no case, accents or differences of width or Unicode form."""
    decomposed = unicodedata.normalize("NFKD", unicodedata.normalize("NFKD", text).casefold())
    return unicodedata.normalize("NFC", _ACCENTS.sub("", decomposed))


def real_path(relative_path: str) -> str:
    """The path without the placeholder of a comic whose own path has gone to another."""
    return _NO_FILE.sub("", relative_path)


def file_name(relative_path: str) -> str:
    return real_path(relative_path).rpartition("/")[2]


def _stem(relative_path: str) -> str:
    name = file_name(relative_path)
    stem, dot, extension = name.rpartition(".")
    # A folder of images may have a dot in its name, which is no extension.
    return stem if dot and stem and len(extension) <= 3 else name


def search_document(fields: Mapping[str, str], relative_path: str) -> Document:
    """The word index's columns for a comic, and the text for the other index."""
    texts = {
        column: fold(" ".join(fields[name] for name in names if name in fields))
        for column, names in _COLUMNS.items()
    }
    texts["filename"] = fold(_stem(relative_path))
    columns = {column: _UNSPACED.sub(r" \1 ", text).rstrip() for column, text in texts.items()}
    # A line each, so that nothing is found across two of them.
    return columns, "\n".join(text for text in texts.values() if text)


def parse_query(query: str) -> Terms:
    """What a search asks for. Punctuation only separates, so no query is an invalid one."""
    words: dict[str, None] = {}
    unspaced: dict[str, None] = {}
    for index, part in enumerate(_UNSPACED.split(fold(query))):
        if index % 2:
            unspaced[part] = None
            continue
        kept = "".join(c if unicodedata.category(c)[0] in "LNM" else " " for c in part)
        for word in kept.split():
            if any(unicodedata.category(c)[0] in "LN" for c in word):
                words[word] = None
    return Terms(tuple(words), tuple(unspaced))


def sort_keys(
    fields: Mapping[str, str], relative_path: str
) -> tuple[str | None, float, float, str]:
    """Where a comic sorts: by series, volume, number, and title or else file name."""
    title = fields.get("Title") or _stem(relative_path)
    # Digits are padded so that "part 9" comes before "part 10".
    padded = _DIGITS.sub(lambda digits: digits[0].lstrip("0").zfill(10), fold(title))
    return (
        fold(fields.get("Series", "")) or None,
        number_sort_key(fields.get("Volume")),
        number_sort_key(fields.get("Number")),
        padded,
    )


def reading_direction(manga: str | None, library_type: LibraryType) -> ReadingDirection:
    """Which way a comic is read, from its ``Manga`` field, or else its library.

    ComicInfo's ``Yes`` means a manga and ``YesAndRightToLeft`` one read from the right. ``Yes``
    is taken to be from the right too: it is all the first version of the format could say.
    """
    if manga in ("Yes", "YesAndRightToLeft"):
        return "rtl"
    if manga == "No":
        return "ltr"
    return "rtl" if library_type is LibraryType.MANGA else "ltr"
