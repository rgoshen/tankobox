"""What every comic format must do."""

import errno
import hashlib
import zipfile
import zlib
from collections.abc import Callable
from io import BytesIO
from pathlib import Path

import pytest
from PIL import Image

from archive_support import (
    MAKERS,
    RAR_MAKERS,
    SMALL,
    FailingStream,
    fingerprint,
    require_unar,
)
from factories import (
    comic_files,
    make_cb7,
    make_cbz,
    make_folder,
    make_pdf,
    page_image,
    page_name,
)
from tankobox.application.ports.comics import ComicSource, UnreadableComic
from tankobox.domain.comic import ComicFormat
from tankobox.infrastructure.archives import open_comic
from tankobox.infrastructure.archives.zip import ZipReader


@pytest.mark.parametrize("make", MAKERS)
def test_reads_pages_in_order(make: Callable[..., Path], tmp_path: Path) -> None:
    if make in RAR_MAKERS:
        require_unar()
    with open_comic(make(tmp_path / "x", pages=12)) as comic:
        assert len(comic.pages) == 12
        assert Image.open(BytesIO(comic.read_page(11))).size == (300, 450)
        if comic.format is not ComicFormat.PDF:
            assert comic.pages == [page_name(n) for n in range(12)]
            assert [comic.read_page(n) for n in range(12)] == [page_image(n) for n in range(12)]


@pytest.mark.parametrize("make", MAKERS)
def test_read_pages_matches_read_page(make: Callable[..., Path], tmp_path: Path) -> None:
    if make in RAR_MAKERS:
        require_unar()
    with open_comic(make(tmp_path / "x", pages=12)) as comic:
        pages = list(comic.read_pages())

        assert sorted(index for index, _ in pages) == list(range(12))
        assert all(data == comic.read_page(index) for index, data in pages)


@pytest.mark.parametrize("make", MAKERS)
def test_reads_comicinfo(make: Callable[..., Path], tmp_path: Path) -> None:
    if make in RAR_MAKERS:
        require_unar()
    xml = "<ComicInfo><Series>S</Series></ComicInfo>"
    with open_comic(make(tmp_path / "x", comicinfo=xml)) as comic:
        expected = None if comic.format is ComicFormat.PDF else xml.encode()
        assert comic.comicinfo() == expected
        assert len(comic.pages) == 3


def test_comicinfo_is_none_when_there_is_none(tmp_path: Path) -> None:
    with open_comic(make_cbz(tmp_path / "x.cbz")) as comic:
        assert comic.comicinfo() is None


def test_the_comicinfo_nearest_the_top_wins(tmp_path: Path) -> None:
    files = [
        ("__MACOSX/ComicInfo.xml", b"mac"),
        ("a/b/ComicInfo.xml", b"deep"),
        ("a/comicinfo.xml", b"near"),
        ("a/p1.png", page_image(0)),
    ]
    with open_comic(make_cbz(tmp_path / "x.cbz", files=files)) as comic:
        assert comic.comicinfo() == b"near"


def test_the_fingerprint_is_sizes_and_crcs_in_reading_order(tmp_path: Path) -> None:
    pages = [page_image(n) for n in range(3)]
    text = "".join(f"{len(page)}:{zlib.crc32(page):08x}\n" for page in pages)
    expected = f"v1:{hashlib.sha256(text.encode()).hexdigest()}"

    assert fingerprint(make_cbz(tmp_path / "x.cbz")) == expected
    assert fingerprint(make_folder(tmp_path / "folder")) == expected


def test_fingerprint_ignores_name_and_metadata(tmp_path: Path) -> None:
    a = make_cbz(tmp_path / "a.cbz")
    b = make_cbz(tmp_path / "b.cbz", comicinfo="<ComicInfo/>", compression=zipfile.ZIP_DEFLATED)

    assert fingerprint(a) == fingerprint(b)
    assert fingerprint(a) != fingerprint(make_cbz(tmp_path / "c.cbz", pages=4))


def empty_file(folder: Path) -> Path:
    path = folder / "x.cbz"
    path.write_bytes(b"")
    return path


def text_file(folder: Path) -> Path:
    path = folder / "x.cbz"
    path.write_text("not a comic")
    return path


def test_one_bad_page_does_not_stop_the_others(tmp_path: Path) -> None:
    path = make_cbz(tmp_path / "x.cbz")
    data = bytearray(path.read_bytes())
    start = data.index(page_image(1))
    data[start + 50] ^= 0xFF
    path.write_bytes(data)

    with open_comic(path) as comic:
        pages = dict(comic.read_pages())

        assert pages == {0: page_image(0), 1: None, 2: page_image(2)}
        with pytest.raises(UnreadableComic):
            comic.read_page(1)


def test_a_file_that_is_gone_is_not_called_damaged(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        open_comic(tmp_path / "missing.cbz")


@pytest.mark.parametrize("allowed", range(6))
def test_a_failing_disk_is_not_called_a_damaged_file(allowed: int, tmp_path: Path) -> None:
    data = make_cbz(tmp_path / "x.cbz").read_bytes()
    stream = FailingStream(data, allowed)
    source = ComicSource("x.cbz", lambda: stream, None)

    with pytest.raises(OSError) as error, open_comic(source) as comic:
        comic.read_page(0)
        comic.read_page(1)
        list(comic.read_pages())

    assert error.value.errno == errno.EIO
    assert stream.closed


@pytest.mark.parametrize("make", [make_cb7, make_pdf])
@pytest.mark.parametrize("allowed", [0, 1, 2, 3])
def test_a_failing_disk_is_reported_for_7z_and_pdf(
    make: Callable[[Path], Path], allowed: int, tmp_path: Path
) -> None:
    data = make(tmp_path / "x").read_bytes()
    stream = FailingStream(data, allowed)
    source = ComicSource("x", lambda: stream, None)

    with pytest.raises(OSError) as error, open_comic(source) as comic:
        comic.read_page(0)
        list(comic.read_pages())

    assert error.value.errno == errno.EIO
    assert stream.closed


BAD_FILES = [
    empty_file,
    text_file,
]


@pytest.mark.parametrize("bad", BAD_FILES)
def test_bad_files_are_unreadable_with_a_reason(
    bad: Callable[[Path], Path], tmp_path: Path
) -> None:
    with pytest.raises(UnreadableComic) as error, open_comic(bad(tmp_path), SMALL) as comic:
        comic.fingerprint()

    assert error.value.reason


def make_large(make: Callable[..., Path], path: Path) -> Path:
    """Four pages, each bigger than any block a reader takes at once."""
    size = (800, 700)
    if make is make_pdf:
        return make_pdf(path, sizes=[size] * 4)
    return make(path, files=comic_files(4, None, size, noise=True))


@pytest.mark.parametrize("make", MAKERS)
def test_other_reads_in_the_middle_of_read_pages(
    make: Callable[..., Path], tmp_path: Path, request: pytest.FixtureRequest
) -> None:
    if make in RAR_MAKERS:
        request.getfixturevalue("unar")
    path = make_large(make, tmp_path / "comic")
    with open_comic(path) as comic:
        expected = {index: comic.read_page(index) for index in range(4)}
        fingerprint_alone = comic.fingerprint()

    pages = {}
    with open_comic(path) as comic:
        for index, data in comic.read_pages():
            pages[index] = data
            assert comic.read_page(0) == expected[0]
            assert comic.read_page(3) == expected[3]
            comic.comicinfo()
            assert comic.fingerprint() == fingerprint_alone

    assert pages == expected


@pytest.mark.parametrize("make", MAKERS)
def test_using_a_closed_reader_is_not_blamed_on_the_comic(
    make: Callable[..., Path], tmp_path: Path, request: pytest.FixtureRequest
) -> None:
    if make in RAR_MAKERS:
        request.getfixturevalue("unar")
    comic = open_comic(make(tmp_path / "comic"))
    comic.close()

    with pytest.raises(ValueError, match="closed"):
        comic.read_page(0)


def test_comicinfo_is_found_beside_pages_named_with_backslashes(tmp_path: Path) -> None:
    files = [("ch\\p1.png", page_image(0)), ("ch\\ComicInfo.xml", b"<ComicInfo/>")]
    path = make_cbz(tmp_path / "x.cbz", files=files)

    with open_comic(path) as comic:
        assert comic.comicinfo() == b"<ComicInfo/>"


def test_running_out_of_memory_is_not_a_damaged_comic(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = make_cbz(tmp_path / "x.cbz")

    def out(*args: object) -> bytes:
        raise MemoryError

    monkeypatch.setattr(ZipReader, "_read", out)

    with open_comic(path) as comic, pytest.raises(MemoryError):
        comic.read_page(0)
