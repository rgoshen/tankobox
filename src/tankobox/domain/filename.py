"""Metadata read from a comic's path.

Names are untrusted, so every pattern here is written to run in linear time: none has a repeated
group, and a run of digits can only be matched from its first digit.
"""

import re
import unicodedata
from collections.abc import Iterator

from tankobox.domain.comic import LibraryType
from tankobox.domain.pages import plain

_COMIC_TYPES = frozenset({"cbz", "cbr", "cb7", "zip", "rar", "7z", "pdf"})

_DIGITS = r"[0-9]+(?:\.[0-9]+)?"
# An issue may be a fraction or carry a short suffix such as "AU" or ".NOW". A lone "D" is left
# for "3D".
_ISSUE = rf"(?:{_DIGITS}½?|[½¼¾])(?:\.[A-Z]{{2,3}}|[A-CE-Z]|[A-Z]{{2,3}}|[a-z])?"

_BRACKETS = re.compile(r"\([^()]*\)|\[[^\[\]]*\]|【[^【】]*】")
_YEAR = re.compile(r"(?:19|20)[0-9]{2}")
_VOLUMES = (
    re.compile(rf"(?<![A-Za-z0-9])(?:(?:volume|vol\.?|v\.)\s*|v)({_DIGITS})(?![0-9])", re.I),
    re.compile(rf"(?:第\s*)?(?<![0-9.])({_DIGITS})\s*巻"),
)
_CHAPTERS = (
    # A digit may come before "c", as in "v03c021". A "c" after the digits is only allowed when it
    # starts another chapter, as in "c001c002" and unlike "c2c".
    re.compile(
        rf"(?<![A-Za-z])(?:(?:chapter|chap\.?|ch\.?)\s*|c)({_DIGITS})(?![0-9]|c(?![0-9]))", re.I
    ),
    re.compile(rf"(?:第\s*)?(?<![0-9.])({_DIGITS})\s*話"),
)
# A folder holding a whole set names it as a total ("全34巻") or a range ("v01-10", "第1-34巻").
# A marker on the far side of the dash only counts if the near side has one too, so that
# "Kaiju No. 8 - v03" stays a single volume. Where the near side is a bare number, a hyphen or
# dash with spaces about it is often what parts a title's number from a volume, as in "Mob Psycho
# 100 - 3巻", so ``_sets`` takes it for a range only if the numbers rise and the title does not
# call the first one "No.".
_MARK = r"(?:volume|vol\.?|v\.?|第)\s*"
# Hyphen, en and em dash, wave dash and tilde. A full-width tilde is already a plain one.
_TO = r"\s*[-\u2013\u2014\u301c~]\s*"
_HYPHEN = r"[-\u2013\u2014]"
_WAVE = r"\s*[\u301c~]\s*"
_SETS = re.compile(
    rf"全\s*{_DIGITS}(?:\s*巻)?"
    rf"|(?:(?<![A-Za-z]){_MARK}{_DIGITS}(?:\s*巻)?{_TO}(?:{_MARK})?"
    rf"|(?<![0-9.]){_DIGITS}\s*巻{_TO}(?:{_MARK})?"
    rf"|(?<![0-9.])(?P<first>{_DIGITS})(?:{_HYPHEN}|{_WAVE}|(?P<spaced>\s*{_HYPHEN}\s*)))"
    rf"(?P<last>{_DIGITS})(?:\s*巻)?(?![0-9A-Za-z])",
    re.I,
)
# A number that a title calls "No.", as in "Kaiju No. 8", is the title's own, so it begins no range
# over a spaced dash. A title must come straight before the "No.", and the number be more than 1:
# otherwise it may well number the volumes of a range, and no volume is better than a wrong one.
# A word for "volume" is no title, and after one the "No." numbers volumes. Accented letters count
# as letters, so that a word ending in "no" is not taken for "No.".
_LATIN = r"A-Za-z\u00c0-\u024f\u1e00-\u1eff"
_NOT_AFTER_VOLUME = "(?<![第全巻])" + "".join(
    rf"(?<!(?<![{_LATIN}]){word})" for word in ("vol", "vols", "volume", "volumes")
)
_TITLE_NUMBER = re.compile(
    rf"(?<=\w){_NOT_AFTER_VOLUME}\s*(?<![{_LATIN}])no\.?\s*({_DIGITS})", re.I
)
# Only "#" can introduce a negative issue; elsewhere a dash is a separator.
_HASH_ISSUE = re.compile(rf"#\s*(-?{_ISSUE})(?![0-9A-Za-z])")
_ISSUE_TOKEN = re.compile(_ISSUE)
_TOKEN = re.compile(r"\S+")
_SORTABLE = re.compile(rf"\s*(-?)((?:{_DIGITS})?)([½¼¾]?)")
# A short number in round brackets, which in manga names a volume. Four digits are a year.
_NOTE_NUMBER = re.compile(r"\(\s*([0-9]{1,3})\s*\)")
# A number written straight after Japanese text.
_AFTER_JAPANESE = re.compile(rf"(?<=[々\u3040-\u30ff\u3400-\u9fff\uff66-\uff9f])({_DIGITS})\Z")
# What follows the first number of a range such as "v01-v03".
_RANGE_END = re.compile(rf"(?:v|c|ch\.?)?\s*{_DIGITS}", re.I)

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

    shown, shadow, year, note_number = _strip_brackets(stem)
    is_manga = library_type is LibraryType.MANGA
    volume = _find(_VOLUMES, shadow)
    number = _find(_CHAPTERS, shadow) if is_manga else None
    number = number or _find((_HASH_ISSUE,), shadow) or _bare_number(shadow, volume, bool(folders))
    if number is None and is_manga:
        number = _find((_AFTER_JAPANESE,), shadow.rstrip())

    markers = [marker for marker in (volume, number) if marker]
    series = _clean(shown[: min((start for start, _, _ in markers), default=len(shown))])

    folder_series, folder_year, folder_volume = _from_folders(folders)
    if not series:
        series, year = folder_series, year or folder_year
    volume_number = volume[2] if volume else None
    # "Title (2)" is a volume, but beside a chapter "(1)" is more likely a repeated download.
    if is_manga and not (volume_number or number):
        volume_number = note_number
    volume_number = volume_number or folder_volume

    fields: dict[str, str] = {}
    fields["Series"] = series or _clean(shown) or stem.strip() or stem or name
    if volume_number:
        fields["Volume"] = _without_leading_zeros(volume_number)
    if number:
        fields["Number"] = _without_leading_zeros(number[2])
    if year:
        fields["Year"] = year
    if markers:
        tail = shown[max(end for _, end, _ in markers) :].strip()
        if tail and tail[0] in f"{_DASHES}:":
            title = _clean(tail)
            if title and not _RANGE_END.fullmatch(title):
                fields["Title"] = title
    return fields


def number_sort_key(number: str | None) -> float:
    """Where an issue or chapter number sorts. A missing or unreadable one sorts last."""
    match = _SORTABLE.match(plain(number or ""))
    if match is None or not (match[2] or match[3]):
        return float("inf")
    value = float(match[2] or 0) + _FRACTIONS.get(match[3], 0)
    return -value if match[1] else value


def _strip_brackets(text: str) -> tuple[str, str, str | None, str | None]:
    """Blank out bracketed notes, keeping positions, and pick up what they say.

    Returns the text to take names from, the same text in plain form to match against, the year, and
    a short number in round brackets with only other notes after it.
    """
    shadow = plain(text)
    shown = list(text)
    matched = list(shadow)
    year = None
    numbered: list[tuple[int, str]] = []
    for note in _BRACKETS.finditer(shadow):
        inside = note[0][1:-1].strip()
        if year is None and _YEAR.fullmatch(inside):
            year = inside
        if match := _NOTE_NUMBER.fullmatch(note[0]):
            numbered.append((note.start(), match[1]))
        blank = " " * len(note[0])
        shown[note.start() : note.end()] = blank
        matched[note.start() : note.end()] = blank
    blanked = "".join(matched)
    end = len(blanked.rstrip())
    note_number = next((value for start, value in numbered if start >= end), None)
    return "".join(shown), blanked, year, note_number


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

    # "c2c" (cover to cover) is a scan note that often follows the number.
    while tokens and (tokens[-1][0] in _DASHES or tokens[-1][0].lower() == "c2c"):
        tokens.pop()
    if tokens and (len(tokens) > 1 or has_series) and _ISSUE_TOKEN.fullmatch(tokens[-1][0]):
        return tokens[-1].start(), tokens[-1].end(), tokens[-1][0]
    return None


def _sets(text: str) -> Iterator[re.Match[str]]:
    """Where ``text`` names a whole set."""
    # As floats, which take a run of digits however long.
    in_title = {match.start(1) for match in _TITLE_NUMBER.finditer(text) if float(match[1]) > 1}
    position = 0
    while found := _SETS.search(text, position):
        if found["spaced"] and (
            found.start("first") in in_title or float(found["last"]) <= float(found["first"])
        ):
            # Another set may begin inside what was passed over.
            position = found.start() + 1
        else:
            yield found
            position = found.end()


def _from_folders(folders: list[str]) -> tuple[str, str | None, str | None]:
    """The series, year and volume named by the folders, looking no higher than the series."""
    volume_number = None
    for folder in reversed(folders):
        shown, shadow, year, _ = _strip_brackets(folder)
        volume = _find(_VOLUMES, shadow)
        end = len(shown)
        if volume:
            start, stop, value = volume
            for found in _sets(shadow):
                # The volume belongs to a whole set, so it says nothing about this file.
                if found.start() < stop and start < found.end():
                    end = found.start()
                    break
            else:
                end = start
                volume_number = volume_number or value
        if series := _clean(shown[:end]):
            return series, year, volume_number
    return "", None, volume_number


def _clean(text: str) -> str:
    return " ".join(text.replace("_", " ").split()).strip(_EDGES)


def _without_leading_zeros(number: str) -> str:
    # Done on the text: converting could fail on a very long run of digits.
    sign = "-" if number.startswith("-") else ""
    stripped = number.removeprefix("-").lstrip("0")
    return sign + (f"0{stripped}" if stripped[:1] in ("", ".") else stripped)
