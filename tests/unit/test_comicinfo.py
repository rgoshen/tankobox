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


def test_a_default_namespace_is_accepted() -> None:
    xml = b'<ComicInfo xmlns="http://example.org/comicinfo"><Title>T</Title></ComicInfo>'

    assert parse_comicinfo(xml) == {"Title": "T"}


@pytest.mark.parametrize("declared", ["Shift_JIS", "shift-jis", "windows-31j"])
def test_a_declared_shift_jis_encoding_is_read(declared: str) -> None:
    text = f'<?xml version="1.0" encoding="{declared}"?><ComicInfo><Title>表紙①</Title></ComicInfo>'

    assert parse_comicinfo(text.encode("cp932")) == {"Title": "表紙①"}


def test_a_doctype_is_still_refused_in_shift_jis() -> None:
    xml = b'<?xml version="1.0" encoding="Shift_JIS"?><!DOCTYPE x [<!ENTITY a "b">]><ComicInfo/>'

    with pytest.raises(UnreadableComic, match="DOCTYPE"):
        parse_comicinfo(xml)


def test_bytes_that_are_not_the_declared_encoding_are_refused() -> None:
    xml = b'<?xml version="1.0" encoding="Shift_JIS"?><ComicInfo><Title>\x81 </Title></ComicInfo>'

    with pytest.raises(UnreadableComic):
        parse_comicinfo(xml)
