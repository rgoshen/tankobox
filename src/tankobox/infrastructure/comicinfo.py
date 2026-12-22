"""Reading ``ComicInfo.xml``, which is untrusted."""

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


class _NoDoctype(ElementTree.TreeBuilder):
    # A document type is how XML declares entities, both external ones and ones that expand
    # without end. ComicInfo never needs one, so it is refused before any entity is declared.
    def doctype(self, name: str, pubid: str | None, system: str | None) -> None:
        raise UnreadableComic("ComicInfo.xml has a DOCTYPE, which is not allowed")


def parse_comicinfo(xml: bytes) -> dict[str, str]:
    """The known fields that have a value, keyed by element name."""
    try:
        parser = ElementTree.XMLParser(target=_NoDoctype())
        parser.feed(xml)
        root = parser.close()
    except (ElementTree.ParseError, LookupError, ValueError) as error:
        raise UnreadableComic("ComicInfo.xml is not valid XML") from error
    if root.tag != "ComicInfo":
        raise UnreadableComic("ComicInfo.xml has the wrong root element")
    return {
        child.tag: text
        for child in root
        if child.tag in FIELDS and (text := (child.text or "").strip())
    }
