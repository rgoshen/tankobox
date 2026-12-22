"""Metadata read from a comic's path.

Names are untrusted, so every pattern here is written to run in linear time: none has a repeated
group, and a run of digits can only be matched from its first digit.
"""

import re
import unicodedata

from tankobox.domain.comic import LibraryType
from tankobox.domain.pages import plain

_COMIC_TYPES = frozenset({"cbz", "cbr", "cb7", "zip", "rar", "7z", "pdf"})

_DIGITS = r"[0-9]+(?:\.[0-9]+)?"
# An issue may be a fraction or carry a short suffix such as "AU". A lone "D" is left for "3D".
_ISSUE = rf"(?:{_DIGITS}½?|[½¼¾])(?:[A-CE-Z]|[A-Z]{{2,3}}|[a-z])?"

_BRACKETS = re.compile(r"\([^()]*\)|\[[^\[\]]*\]|【[^【】]*】")
_YEAR = re.compile(r"(?:19|20)[0-9]{2}")
_VOLUMES = (
    re.compile(rf"(?<![A-Za-z0-9])(?:(?:volume|vol\.?|v\.)\s*|v)({_DIGITS})(?![0-9])", re.I),
    re.compile(rf"(?:第\s*)?(?<![0-9.])({_DIGITS})\s*巻"),
)
_CHAPTERS = (
    # A digit may come before "c", as in "v03c021".
    re.compile(rf"(?<![A-Za-z])(?:(?:chapter|chap\.?|ch\.?)\s*|c)({_DIGITS})(?![0-9])", re.I),
    re.compile(rf"(?:第\s*)?(?<![0-9.])({_DIGITS})\s*話"),
)
_HASH_ISSUE = re.compile(rf"#\s*({_ISSUE})(?![0-9A-Za-z])")
_ISSUE_TOKEN = re.compile(_ISSUE)
_TOKEN = re.compile(r"\S+")
_SORTABLE = re.compile(rf"\s*(-?(?:{_DIGITS})?)([½¼¾]?)")

_DASHES = "-\u2013\u2014"
_EDGES = f" {_DASHES},:#"
_FRACTIONS = {"½": 0.5, "¼": 0.25, "¾": 0.75}

# A marker is where a volume or number was found, and its value.
type _Marker = tuple[int, int, str]


def parse_filename(relative_path: str, library_type: LibraryType) -> dict[str, str]:
    """The metadata in a comic's name and folders. ``Series`` is always present."""
    *folders, name = unicodedata.normalize("NFC", relative_path).split("/")
    stem, dot, extension = name.rpartition(".")
    if not dot or extension.lower() not in _COMIC_TYPES:
        stem = name

    shown, shadow, year = _strip_brackets(stem)
    volume = _find(_VOLUMES, shadow)
    number = _find(_CHAPTERS, shadow) if library_type is LibraryType.MANGA else None
    number = number or _find((_HASH_ISSUE,), shadow) or _bare_number(shadow, volume, bool(folders))

    markers = [marker for marker in (volume, number) if marker]
    series = _clean(shown[: min((start for start, _, _ in markers), default=len(shown))])

    fields: dict[str, str] = {}
    if not series:
        series, folder_year = _from_folders(folders)
        year = year or folder_year
    fields["Series"] = series or _clean(shown) or stem.strip() or stem or name
    if volume:
        fields["Volume"] = _without_leading_zeros(volume[2])
    if number:
        fields["Number"] = _without_leading_zeros(number[2])
    if year:
        fields["Year"] = year
    if markers:
        tail = shown[max(end for _, end, _ in markers) :].strip()
        if tail and tail[0] in f"{_DASHES}:" and (title := _clean(tail)):
            fields["Title"] = title
    return fields


def number_sort_key(number: str | None) -> float:
    """Where an issue or chapter number sorts. A missing or unreadable one sorts last."""
    match = _SORTABLE.match(plain(number or ""))
    if match is None or not (match[1].lstrip("-") or match[2]):
        return float("inf")
    return float(match[1] or 0) + _FRACTIONS.get(match[2], 0)


def _strip_brackets(text: str) -> tuple[str, str, str | None]:
    """Blank out bracketed notes, keeping positions, and pick up a year from them.

    Returns the text to take names from, the same text in plain form to match against, and the year.
    """
    shadow = plain(text)
    shown = list(text)
    matched = list(shadow)
    year = None
    for note in _BRACKETS.finditer(shadow):
        inside = note[0][1:-1].strip()
        if year is None and _YEAR.fullmatch(inside):
            year = inside
        blank = " " * len(note[0])
        shown[note.start() : note.end()] = blank
        matched[note.start() : note.end()] = blank
    return "".join(shown), "".join(matched), year


def _find(patterns: tuple[re.Pattern[str], ...], text: str) -> _Marker | None:
    for pattern in patterns:
        if match := pattern.search(text):
            return match.start(), match.end(), match[1]
    return None


def _bare_number(text: str, volume: _Marker | None, in_folder: bool) -> _Marker | None:
    """An issue number written without "#" or a chapter marker."""
    # After a volume marker, only what follows it can be the number: "X-Men 2099 v01" has none.
    offset = volume[1] if volume else 0
    tokens = list(_TOKEN.finditer(text, offset))
    has_series = volume is not None or in_folder

    # "Saga 001 - Title": a zero-padded number followed by a dash is the issue.
    for index in range(len(tokens) - 1):
        token = tokens[index]
        if (
            token[0].startswith("0")
            and tokens[index + 1][0] in _DASHES
            and (index or has_series)
            and _ISSUE_TOKEN.fullmatch(token[0])
        ):
            return token.start(), token.end(), token[0]

    while tokens and tokens[-1][0] in _DASHES:
        tokens.pop()
    if tokens and (len(tokens) > 1 or has_series) and _ISSUE_TOKEN.fullmatch(tokens[-1][0]):
        return tokens[-1].start(), tokens[-1].end(), tokens[-1][0]
    return None


def _from_folders(folders: list[str]) -> tuple[str, str | None]:
    """The series and year named by the nearest folder that has a series."""
    for folder in reversed(folders):
        shown, shadow, year = _strip_brackets(folder)
        volume = _find(_VOLUMES, shadow)
        if series := _clean(shown[: volume[0]] if volume else shown):
            return series, year
    return "", None


def _clean(text: str) -> str:
    return " ".join(text.replace("_", " ").split()).strip(_EDGES)


def _without_leading_zeros(number: str) -> str:
    # Done on the text: converting could fail on a very long run of digits.
    stripped = number.lstrip("0")
    return f"0{stripped}" if stripped[:1] in ("", ".") else stripped
