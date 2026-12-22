"""Reading ``ComicInfo.xml``, which is untrusted."""

import codecs
import re
from xml.etree import ElementTree

from tankobox.infrastructure.archives import UnreadableComic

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


_DECLARED_ENCODING = re.compile(rb"""<\?xml[^>]*?encoding\s*=\s*["']([A-Za-z0-9._-]+)["']""")


class _NoDoctype(ElementTree.TreeBuilder):
    # A document type is how XML declares entities, both external ones and ones that expand
    # without end. ComicInfo never needs one, so it is refused before any entity is declared.
    def doctype(self, name: str, pubid: str | None, system: str | None) -> None:
        raise UnreadableComic("ComicInfo.xml has a DOCTYPE, which is not allowed")


def _parse(xml: bytes | str) -> ElementTree.Element:
    parser = ElementTree.XMLParser(target=_NoDoctype())
    parser.feed(xml)
    root: ElementTree.Element = parser.close()
    return root


def _decode(xml: bytes) -> str:
    """``xml`` as text, for an encoding the parser cannot read itself, such as Shift-JIS."""
    declared = _DECLARED_ENCODING.search(xml[:200])
    if declared is None:
        raise ValueError("no encoding is declared")
    encoding = codecs.lookup(declared[1].decode("ascii")).name
    # What Windows calls Shift-JIS has more characters than the standard does.
    return xml.decode("cp932" if encoding == "shift_jis" else encoding)


def parse_comicinfo(xml: bytes) -> dict[str, str]:
    """The known fields that have a value, keyed by element name."""
    try:
        try:
            root = _parse(xml)
        except ValueError:
            root = _parse(_decode(xml))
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
