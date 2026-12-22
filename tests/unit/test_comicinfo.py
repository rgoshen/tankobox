import pytest

from tankobox.infrastructure.archives import UnreadableComic
from tankobox.infrastructure.comicinfo import parse_comicinfo

SAMPLE = """<?xml version="1.0" encoding="utf-8"?>
<ComicInfo xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">
  <Series> 冒険の書 </Series>
  <Number>21</Number>
  <Volume>3</Volume>
  <Writer>A. Writer, B. Writer</Writer>
  <Manga>YesAndRightToLeft</Manga>
  <PageCount>180</PageCount>
  <Title></Title>
  <Pages><Page Image="0" Type="FrontCover" /></Pages>
  <Unknown>something</Unknown>
</ComicInfo>
""".encode()

XXE_SAMPLE = b"""<?xml version="1.0"?>
<!DOCTYPE ComicInfo [<!ENTITY secret SYSTEM "file:///etc/passwd">]>
<ComicInfo><Series>&secret;</Series></ComicInfo>
"""

BILLION_LAUGHS = b"""<?xml version="1.0"?>
<!DOCTYPE ComicInfo [
  <!ENTITY a "aaaaaaaaaa">
  <!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">
]>
<ComicInfo><Series>&b;</Series></ComicInfo>
"""


def test_reads_the_known_fields_and_ignores_the_rest() -> None:
    assert parse_comicinfo(SAMPLE) == {
        "Series": "冒険の書",
        "Number": "21",
        "Volume": "3",
        "Writer": "A. Writer, B. Writer",
        "Manga": "YesAndRightToLeft",
        "PageCount": "180",
    }


@pytest.mark.parametrize("xml", [XXE_SAMPLE, BILLION_LAUGHS, b"<!DOCTYPE ComicInfo><ComicInfo/>"])
def test_comicinfo_refuses_external_entities(xml: bytes) -> None:
    with pytest.raises(UnreadableComic) as error:
        parse_comicinfo(xml)

    assert "DOCTYPE" in error.value.reason


@pytest.mark.parametrize(
    "xml",
    [
        b"",
        b"not xml",
        b"<ComicInfo><Series>cut",
        b"<Other><Series>x</Series></Other>",
        b'<?xml version="1.0" encoding="nonsense"?><ComicInfo/>',
    ],
)
def test_bad_comicinfo_is_unreadable(xml: bytes) -> None:
    with pytest.raises(UnreadableComic) as error:
        parse_comicinfo(xml)

    assert error.value.reason
