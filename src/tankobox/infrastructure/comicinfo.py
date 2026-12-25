"""Reading ``ComicInfo.xml``, which is untrusted."""

import codecs
import re
from xml.etree import ElementTree

from tankobox.application.ports.comics import UnreadableComic

# The simple elements of the ComicInfo 2.1 schema. ``Pages`` describes images and is not read.
FIELDS = frozenset(
    """
    Title Series Number Count Volume AlternateSeries AlternateNumber AlternateCount Summary Notes
    Year Month Day Writer Penciller Inker Colorist Letterer CoverArtist Editor Translator Publisher
    Imprint Genre Tags Web PageCount LanguageISO Format BlackAndWhite Manga Characters Teams
    Locations ScanInformation StoryArc StoryArcNumber SeriesGroup AgeRating CommunityRating
    MainCharacterOrTeam Review GTIN
    """.split()  # noqa: SIM905 (a list of names reads better as a block)
)


# The encodings real files declare, by Python's name for each, and the codec to read it with.
# The file chooses the name, and some of Python's codecs take minutes on a small input, so no
# other is ever run.
# The single-byte ones are tables that decode in linear time. There is no ISO 8859-12.
_SINGLE_BYTE = [f"iso8859-{part}" for part in range(1, 17) if part != 12] + [
    f"cp125{page}" for page in range(9)
]
_ENCODINGS = {
    name: name for name in ("utf-8", "utf-16", "utf-16-le", "utf-16-be", "ascii", *_SINGLE_BYTE)
} | {
    "cp932": "cp932",
    # What Windows calls Shift-JIS has more characters than the standard does.
    "shift_jis": "cp932",
    "euc_jp": "euc_jp",
    "gb2312": "gb18030",
    "gbk": "gb18030",
    "gb18030": "gb18030",
    "big5": "big5",
    "cp950": "cp950",
    "euc_kr": "cp949",
    "cp949": "cp949",
}
# A declaration can only be at the very start.
_DECLARATION = re.compile(rb"""<\?xml[^>]*?encoding\s*=\s*["']([A-Za-z0-9._-]+)["']""")


class _NoDoctype(ElementTree.TreeBuilder):
    # A document type is how XML declares entities, both external ones and ones that expand
    # without end. ComicInfo never needs one, so it is refused before any entity is declared.
    def doctype(self, name: str, pubid: str | None, system: str | None) -> None:
        raise UnreadableComic("ComicInfo.xml has a DOCTYPE, which is not allowed")


def _decode(xml: bytes) -> str:
    """``xml`` as text.

    The parser is always given text. Left to read bytes, it would run whichever codec the file
    names.
    """
    if xml.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return xml.decode("utf-16")
    # UTF-16 without a mark shows as a zero byte beside the first "<".
    if xml.startswith(b"<\0"):
        return xml.decode("utf-16-le")
    if xml.startswith(b"\0<"):
        return xml.decode("utf-16-be")
    xml = xml.removeprefix(codecs.BOM_UTF8)
    declared = _DECLARATION.match(xml)
    if declared is None:
        return xml.decode("utf-8")
    encoding = _ENCODINGS.get(codecs.lookup(declared[1].decode("ascii")).name)
    if encoding is None:
        raise UnreadableComic("ComicInfo.xml uses a text encoding that is not supported")
    return xml.decode(encoding)


def parse_comicinfo(xml: bytes) -> dict[str, str]:
    """The known fields that have a value, keyed by element name."""
    try:
        parser = ElementTree.XMLParser(target=_NoDoctype())
        parser.feed(_decode(xml))
        root: ElementTree.Element = parser.close()
    except (ElementTree.ParseError, LookupError, ValueError) as error:
        raise UnreadableComic("ComicInfo.xml is not valid XML") from error
    # Some writers put every element in a default namespace.
    namespace = root.tag[: root.tag.rfind("}") + 1]
    if root.tag != f"{namespace}ComicInfo":
        raise UnreadableComic("ComicInfo.xml has the wrong root element")
    return {
        name: text
        for child in root
        if (name := child.tag.removeprefix(namespace)) in FIELDS
        and (text := (child.text or "").strip())
    }
