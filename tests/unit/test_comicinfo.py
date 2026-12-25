import codecs
import encodings.idna
import encodings.punycode
from collections.abc import Callable, Iterator
from typing import Any

import pytest

from tankobox.application.ports.comics import UnreadableComic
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


def declaring(encoding: str, body: str = "<ComicInfo><Title>T</Title></ComicInfo>") -> str:
    return f'<?xml version="1.0" encoding="{encoding}"?>{body}'


@pytest.mark.parametrize(
    ("declared", "codec"),
    [
        ("UTF-8", "utf-8"),
        ("utf-8", "utf-8-sig"),
        ("UTF-16", "utf-16"),
        ("UTF-16", "utf-16-le"),
        ("UTF-16BE", "utf-16-be"),
        ("us-ascii", "ascii"),
        ("ISO-8859-1", "latin-1"),
        ("windows-1252", "cp1252"),
        ("ISO-8859-2", "iso8859-2"),
        ("ISO-8859-15", "iso8859-15"),
        ("windows-1250", "cp1250"),
        ("windows-1251", "cp1251"),
        ("windows-1258", "cp1258"),
        ("cp932", "cp932"),
        ("EUC-JP", "euc_jp"),
        ("GB2312", "gbk"),
        ("GBK", "gbk"),
        ("GB18030", "gb18030"),
        ("Big5", "big5"),
        ("EUC-KR", "euc_kr"),
    ],
)
def test_the_usual_encodings_are_read(declared: str, codec: str) -> None:
    assert parse_comicinfo(declaring(declared).encode(codec)) == {"Title": "T"}


@pytest.fixture
def decodings(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[str]]:
    """Which of these codecs were run. ``spy`` stands for any codec Python may have."""
    ran: list[str] = []

    def record(name: str, real: Callable[..., Any]) -> Callable[..., Any]:
        def run(*args: Any) -> Any:
            ran.append(name)
            return real(*args)

        return run

    def search(name: str) -> codecs.CodecInfo | None:
        if name != "spy":
            return None
        latin = codecs.lookup("latin-1")
        return codecs.CodecInfo(latin.encode, record("spy", latin.decode), name="spy")

    codecs.register(search)
    punycode = encodings.punycode.punycode_decode
    monkeypatch.setattr(encodings.punycode, "punycode_decode", record("punycode", punycode))
    monkeypatch.setattr(encodings.idna, "ToUnicode", record("idna", encodings.idna.ToUnicode))
    yield ran
    codecs.unregister(search)


@pytest.mark.parametrize(
    "declared",
    ["punycode", "idna", "unicode_escape", "raw_unicode_escape", "rot13", "utf-7", "spy"],
)
def test_an_unusual_encoding_is_refused_without_being_run(
    declared: str, decodings: list[str]
) -> None:
    with pytest.raises(UnreadableComic) as error:
        parse_comicinfo(declaring(declared).encode("ascii"))

    assert error.value.reason == "ComicInfo.xml uses a text encoding that is not supported"
    assert decodings == []


def test_a_declaration_is_found_however_long_it_is() -> None:
    xml = f'<?xml version="1.0"{" " * 500}encoding="punycode"?><ComicInfo/>'.encode()

    with pytest.raises(UnreadableComic, match="encoding"):
        parse_comicinfo(xml)
