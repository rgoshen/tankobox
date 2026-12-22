import errno
import hashlib
import io
import os
import shutil
import subprocess
import threading
import zipfile
import zlib
from collections.abc import Callable
from io import BytesIO
from pathlib import Path
from typing import BinaryIO

import py7zr
import pytest
import rarfile
from PIL import Image

from factories import (
    Copy,
    comic_files,
    make_cb7,
    make_cbz,
    make_folder,
    make_pdf,
    make_rar4,
    make_rar5,
    page_image,
    page_name,
)
from tankobox.domain.comic import ComicFormat
from tankobox.infrastructure.archives import (
    ComicSource,
    Limits,
    MissingToolError,
    UnreadableComic,
    open_comic,
    rar,
)

MAKERS = [make_cbz, make_cb7, make_pdf, make_folder, make_rar4, make_rar5]
RAR_MAKERS = [make_rar4, make_rar5]
RAR_KINDS = ["rar4.cbr", "rar5.cbr", "solid.cbr", "blake2.cbr"]
DATA = Path(__file__).parents[1] / "data"
SMALL = Limits(max_entries=20, max_unpacked_bytes=2_000_000, max_page_bytes=1_000_000)


def fingerprint(source: Path | ComicSource) -> str:
    with open_comic(source) as comic:
        return comic.fingerprint()


def require_unar() -> None:
    if shutil.which("unar") is None:
        if os.environ.get("CI"):
            pytest.fail("unar is not installed, and RAR tests must run in CI")
        pytest.skip("unar is not installed; install it to run the RAR tests")


@pytest.fixture
def unar() -> None:
    require_unar()


class CountingStream(io.RawIOBase):
    def __init__(self, path: Path, source: CountingSource) -> None:
        super().__init__()
        self._file = path.open("rb", buffering=0)
        self._source = source

    def read(self, size: int = -1) -> bytes:
        data = self._file.read(size) or b""
        self._source.bytes_read += len(data)
        return data

    def seek(self, offset: int, whence: int = 0) -> int:
        return self._file.seek(offset, whence)

    def tell(self) -> int:
        return self._file.tell()

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def close(self) -> None:
        self._file.close()
        super().close()


class CountingSource:
    """A comic with no local path, as in the cloud, that counts what is read from it."""

    def __init__(self, path: Path) -> None:
        self.path = path
        self.size = path.stat().st_size
        self.bytes_read = 0
        self.streams: list[BinaryIO] = []
        self.source = ComicSource(path.name, self._open, None)

    def _open(self) -> BinaryIO:
        stream = CountingStream(self.path, self)
        self.streams.append(stream)  # type: ignore[arg-type]
        return stream  # type: ignore[return-value]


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


def test_cbz_index_and_cover_read_a_small_part_of_the_file(tmp_path: Path) -> None:
    path = make_cbz(tmp_path / "big.cbz", pages=200, size=(64, 64), noise=True)
    source = CountingSource(path)

    with open_comic(source.source) as comic:
        assert comic.format is ComicFormat.CBZ
        comic.fingerprint()
        comic.read_page(0)

    assert source.bytes_read < source.size * 0.05
    assert all(stream.closed for stream in source.streams)


def test_zip_named_cbr_opens(tmp_path: Path) -> None:
    with open_comic(make_cbz(tmp_path / "x.cbr")) as comic:
        assert comic.format is ComicFormat.CBZ


@pytest.mark.parametrize("prefix", [b"Rar!\x1a\x07\x00", b"%PDF-1.7\n", b"junk"])
@pytest.mark.parametrize("local", [True, False])
def test_cloud_file_is_a_zip_only_when_it_starts_as_one(
    prefix: bytes, local: bool, tmp_path: Path
) -> None:
    path = tmp_path / "x"
    path.write_bytes(prefix + bytes(500) + make_cbz(tmp_path / "inner.cbz").read_bytes())
    source = path if local else CountingSource(path).source
    assert zipfile.is_zipfile(path)

    with pytest.raises(UnreadableComic), open_comic(source) as comic:
        assert comic.format is not ComicFormat.CBZ
        raise UnreadableComic("opened as another format")


def truncated_zip(folder: Path) -> Path:
    path = make_cbz(folder / "x.cbz")
    path.write_bytes(path.read_bytes()[: path.stat().st_size // 2])
    return path


def truncated_zip_holding_a_zip(folder: Path) -> Path:
    inner = make_cbz(folder / "inner.cbz").read_bytes()
    files = [("p1.png", page_image(0)), ("extra.zip", inner), ("p2.png", page_image(1))]
    path = make_cbz(folder / "x.cbz", files=files)
    path.write_bytes(path.read_bytes()[: path.read_bytes().rindex(b"p2.png") - 100])
    assert zipfile.is_zipfile(path)
    return path


def empty_file(folder: Path) -> Path:
    path = folder / "x.cbz"
    path.write_bytes(b"")
    return path


def text_file(folder: Path) -> Path:
    path = folder / "x.cbz"
    path.write_text("not a comic")
    return path


def zip_without_images(folder: Path) -> Path:
    return make_cbz(folder / "x.cbz", files=[("readme.txt", b"hello")])


def empty_folder(folder: Path) -> Path:
    path = folder / "x"
    path.mkdir()
    return path


def set_zip_field(path: Path, local: int, central: int, value: bytes) -> Path:
    """Overwrite a header field of every entry, at its offset in each kind of header."""
    data = bytearray(path.read_bytes())
    for signature, offset in ((b"PK\x03\x04", local), (b"PK\x01\x02", central)):
        start = data.find(signature)
        while start != -1:
            data[start + offset : start + offset + len(value)] = value
            start = data.find(signature, start + 4)
    path.write_bytes(data)
    return path


def encrypted_zip(folder: Path) -> Path:
    return set_zip_field(make_cbz(folder / "x.cbz"), 6, 8, b"\x01\x00")


def too_many_entries(folder: Path) -> Path:
    files = [(f"{n}.txt", b"") for n in range(30)] + [("p1.png", page_image(0))]
    return make_cbz(folder / "x.cbz", files=files)


def zip_bomb(folder: Path) -> Path:
    files = [(f"p{n}.png", bytes(900_000)) for n in range(5)]
    return make_cbz(folder / "x.cbz", files=files, compression=zipfile.ZIP_DEFLATED)


def oversized_page(folder: Path) -> Path:
    files = [("p1.png", bytes(1_100_000))]
    return make_cbz(folder / "x.cbz", files=files, compression=zipfile.ZIP_DEFLATED)


def bzip2_zip(folder: Path) -> Path:
    # Python unpacks bzip2 without bound, so a tiny entry could fill the memory.
    return make_cbz(folder / "x.cbz", compression=zipfile.ZIP_BZIP2)


def garbage_after_zip_signature(folder: Path) -> Path:
    path = folder / "x.cbz"
    path.write_bytes(b"PK\x03\x04" + bytes(range(256)) * 4)
    return path


BAD_FILES = [
    truncated_zip,
    truncated_zip_holding_a_zip,
    empty_file,
    text_file,
    zip_without_images,
    empty_folder,
    encrypted_zip,
    too_many_entries,
    zip_bomb,
    oversized_page,
    bzip2_zip,
    garbage_after_zip_signature,
]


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


def test_a_page_that_unpacks_past_its_declared_size_is_cut_there(tmp_path: Path) -> None:
    path = make_cbz(
        tmp_path / "x.cbz", files=[("p1.png", bytes(5000))], compression=zipfile.ZIP_DEFLATED
    )
    set_zip_field(path, 22, 24, (100).to_bytes(4, "little"))

    with open_comic(path) as comic, pytest.raises(UnreadableComic):
        comic.read_page(0)


def test_read_pages_stops_at_the_total_really_unpacked(tmp_path: Path) -> None:
    folder = make_folder(tmp_path / "x")
    total = sum(file.stat().st_size for file in folder.iterdir())

    with open_comic(folder, Limits(max_unpacked_bytes=total)) as comic:
        (folder / page_name(1)).write_bytes(bytes(total))
        with pytest.raises(UnreadableComic):
            list(comic.read_pages())


def test_a_folder_page_that_grew_past_the_limit_is_not_read(tmp_path: Path) -> None:
    folder = make_folder(tmp_path / "x")
    with open_comic(folder, SMALL) as comic:
        (folder / page_name(1)).write_bytes(bytes(1_100_000))

        assert dict(comic.read_pages())[1] is None


def test_a_folder_lists_only_its_own_real_files(tmp_path: Path) -> None:
    folder = make_folder(tmp_path / "x")
    (folder / "sub").mkdir()
    (folder / "sub" / "p9.png").write_bytes(page_image(8))
    (tmp_path / "outside.png").write_bytes(page_image(7))
    (folder / "p4.png").symlink_to(tmp_path / "outside.png")

    with open_comic(folder) as comic:
        assert comic.format is ComicFormat.FOLDER
        assert comic.pages == ["p1.png", "p2.png", "p3.png"]


def test_a_file_that_is_gone_is_not_called_damaged(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        open_comic(tmp_path / "missing.cbz")


def test_a_folder_page_that_is_gone_is_not_called_damaged(tmp_path: Path) -> None:
    folder = make_folder(tmp_path / "x")
    with open_comic(folder) as comic:
        (folder / page_name(1)).unlink()

        with pytest.raises(FileNotFoundError):
            list(comic.read_pages())


class FailingStream(BytesIO):
    """A share that drops out after ``allowed`` reads."""

    def __init__(self, data: bytes, allowed: int) -> None:
        super().__init__(data)
        self.allowed = allowed

    def read(self, size: int | None = -1) -> bytes:
        if self.allowed == 0:
            raise OSError(errno.EIO, "I/O error")
        self.allowed -= 1
        return super().read(size)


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


def test_a_7z_fingerprint_matches_the_zip_with_the_same_pages(tmp_path: Path) -> None:
    cb7 = make_cb7(tmp_path / "x.cb7", comicinfo="<ComicInfo/>")

    assert fingerprint(cb7) == fingerprint(make_cbz(tmp_path / "x.cbz"))
    with open_comic(cb7) as comic:
        assert comic.format is ComicFormat.CB7


@pytest.fixture
def spy_extract(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Records each time an archive is unpacked."""
    calls: list[str] = []
    extractall = py7zr.SevenZipFile.extractall

    def seven_zip(archive: py7zr.SevenZipFile, *args: object, **kwargs: object) -> None:
        calls.append("7z")
        extractall(archive, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(py7zr.SevenZipFile, "extractall", seven_zip)
    return calls


def test_read_pages_unpacks_a_solid_7z_once(tmp_path: Path, spy_extract: list[str]) -> None:
    path = make_cb7(tmp_path / "x.cb7", pages=12)
    with py7zr.SevenZipFile(path) as archive:
        assert archive.archiveinfo().solid

    with open_comic(path) as comic:
        assert len(list(comic.read_pages())) == 12

    assert spy_extract == ["7z"]


def test_one_bad_page_does_not_stop_the_others_in_a_solid_7z(tmp_path: Path) -> None:
    path = make_cb7(tmp_path / "x.cb7", filters=[{"id": py7zr.FILTER_COPY}])
    data = bytearray(path.read_bytes())
    data[data.index(page_image(1)) + 50] ^= 0xFF
    path.write_bytes(data)

    with open_comic(path) as comic:
        assert dict(comic.read_pages()) == {0: page_image(0), 1: None, 2: page_image(2)}
        with pytest.raises(UnreadableComic):
            comic.read_page(1)
        assert comic.read_page(0) == page_image(0)


def test_damaged_7z_data_gives_none_for_what_is_lost(tmp_path: Path) -> None:
    path = make_cb7(tmp_path / "x.cb7")
    data = bytearray(path.read_bytes())
    data[40:80] = bytes(40)
    path.write_bytes(data)

    with open_comic(path) as comic:
        pages = dict(comic.read_pages())

        assert sorted(pages) == [0, 1, 2]
        assert None in pages.values()


def test_entries_that_share_a_name_are_all_pages(tmp_path: Path) -> None:
    files = [("p1.png", page_image(0)), ("p1.png", page_image(1))]
    for make in (make_cbz, make_cb7):
        if make is make_cbz:
            with pytest.warns(UserWarning, match="Duplicate name"):
                path = make(tmp_path / make.__name__, files=files)
        else:
            path = make(tmp_path / make.__name__, files=files)
        with open_comic(path) as comic:
            expected = [page_image(0), page_image(1)]
            assert [comic.read_page(0), comic.read_page(1)] == expected
            assert [data for _, data in sorted(comic.read_pages())] == expected


def test_stopping_early_leaves_no_thread_behind(tmp_path: Path) -> None:
    before = threading.active_count()
    with open_comic(make_cb7(tmp_path / "x.cb7", pages=12)) as comic:
        pages = comic.read_pages()
        next(pages)
        pages.close()  # type: ignore[attr-defined]

    assert threading.active_count() == before


def make_7z_with_names(path: Path, names: list[str]) -> Path:
    """py7zr will not write an unsafe name, so put them into a new archive's listing."""
    with py7zr.SevenZipFile(path, "w") as archive:
        for number in range(len(names)):
            archive.writestr(page_image(number), f"{number}.png")
        for number, name in enumerate(names):
            archive.files.files_list[number]["filename"] = name  # type: ignore[attr-defined]
    with py7zr.SevenZipFile(path) as archive:
        assert archive.getnames() == names
    return path


def test_a_7z_climbing_out_of_itself_is_unreadable(tmp_path: Path) -> None:
    path = make_7z_with_names(tmp_path / "x.cb7", ["p1.png", "../../escape"])

    with pytest.raises(UnreadableComic), open_comic(path) as comic:
        comic.read_page(0)


def test_an_absolute_name_in_a_7z_is_only_a_name(tmp_path: Path) -> None:
    target = tmp_path / "written.png"
    path = make_7z_with_names(tmp_path / "x.cb7", [str(target)])

    with open_comic(path) as comic:
        assert comic.read_page(0) == page_image(0)
        assert [data for _, data in comic.read_pages()] == [page_image(0)]

    assert not target.exists()


def encrypted_7z(folder: Path) -> Path:
    return make_cb7(folder / "x.cb7", password="secret")


def encrypted_7z_names(folder: Path) -> Path:
    path = folder / "x.cb7"
    with py7zr.SevenZipFile(path, "w", password="secret", header_encryption=True) as archive:
        archive.writestr(page_image(0), "p1.png")
    return path


def truncated_7z(folder: Path) -> Path:
    path = make_cb7(folder / "x.cb7")
    path.write_bytes(path.read_bytes()[: path.stat().st_size // 2])
    return path


def bomb_7z(folder: Path) -> Path:
    return make_cb7(folder / "x.cb7", files=[(f"p{n}.png", bytes(900_000)) for n in range(5)])


def crowded_7z(folder: Path) -> Path:
    files = [(f"{n}.txt", b"x") for n in range(30)] + [("p1.png", page_image(0))]
    return make_cb7(folder / "x.cb7", files=files)


def broken_pdf(folder: Path) -> Path:
    path = folder / "x.pdf"
    path.write_bytes(b"%PDF-1.7\n" + bytes(range(256)) * 4)
    return path


def truncated_pdf(folder: Path) -> Path:
    path = make_pdf(folder / "x.pdf")
    path.write_bytes(path.read_bytes()[: path.stat().st_size // 2])
    return path


def long_pdf(folder: Path) -> Path:
    return make_pdf(folder / "x.pdf", pages=21)


BAD_FILES += [
    encrypted_7z,
    encrypted_7z_names,
    truncated_7z,
    bomb_7z,
    crowded_7z,
    broken_pdf,
    truncated_pdf,
    long_pdf,
]


@pytest.mark.parametrize("bad", BAD_FILES)
def test_bad_files_are_unreadable_with_a_reason(
    bad: Callable[[Path], Path], tmp_path: Path
) -> None:
    with pytest.raises(UnreadableComic) as error, open_comic(bad(tmp_path), SMALL) as comic:
        comic.fingerprint()

    assert error.value.reason


def test_a_pdf_fingerprint_is_of_the_file_itself(tmp_path: Path) -> None:
    path = make_pdf(tmp_path / "x.pdf")

    assert fingerprint(path) == f"v1:{hashlib.sha256(path.read_bytes()).hexdigest()}"


def test_pdf_pages_render_in_order_as_jpeg(tmp_path: Path) -> None:
    with open_comic(make_pdf(tmp_path / "x.pdf", pages=12)) as comic:
        assert comic.format is ComicFormat.PDF
        for index, data in [(n, comic.read_page(n)) for n in range(12)]:
            image = Image.open(BytesIO(data))
            assert image.format == "JPEG"
            drawn = Image.open(BytesIO(page_image(index))).getpixel((150, 200))
            rendered = image.convert("RGB").getpixel((150, 200))
            assert isinstance(drawn, tuple) and isinstance(rendered, tuple)
            assert all(abs(a - b) < 8 for a, b in zip(drawn, rendered, strict=True))


def test_a_pdf_page_too_large_to_render_is_skipped(tmp_path: Path) -> None:
    path = make_pdf(tmp_path / "x.pdf", sizes=[(300, 450), (400, 400), (300, 450)])

    with open_comic(path, Limits(max_pixels=150_000)) as comic:
        pages = dict(comic.read_pages())

        assert pages[1] is None
        assert pages[0] is not None and pages[2] is not None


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


@pytest.mark.parametrize("name", RAR_KINDS)
def test_every_rar_kind_has_the_same_fingerprint_as_its_cbz(name: str, unar: None) -> None:
    with open_comic(DATA / name) as comic, open_comic(DATA / "same-pages.cbz") as cbz:
        assert comic.format is ComicFormat.CBR
        assert comic.fingerprint() == cbz.fingerprint()
        assert comic.read_page(2) == cbz.read_page(2)
        assert sorted(comic.read_pages()) == sorted(cbz.read_pages())


@pytest.mark.parametrize("make", RAR_MAKERS)
def test_a_stored_rar_fingerprint_matches_the_zip(
    make: Callable[..., Path], tmp_path: Path
) -> None:
    cbr = make(tmp_path / "x.cbr", comicinfo="<ComicInfo/>")

    assert fingerprint(cbr) == fingerprint(make_cbz(tmp_path / "x.cbz"))


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[subprocess.Popen[bytes]]:
    """Every program the RAR reader starts."""
    processes: list[subprocess.Popen[bytes]] = []
    popen = subprocess.Popen

    def record(*args: object, **kwargs: object) -> subprocess.Popen[bytes]:
        process: subprocess.Popen[bytes] = popen(*args, **kwargs)  # type: ignore[call-overload]
        processes.append(process)
        return process

    monkeypatch.setattr(rar.subprocess, "Popen", record)
    return processes


@pytest.mark.parametrize("name", RAR_KINDS)
def test_read_pages_unpacks_a_rar_once(
    name: str, unar: None, started: list[subprocess.Popen[bytes]]
) -> None:
    with open_comic(DATA / name) as comic:
        assert len(list(comic.read_pages())) == 6

    assert len(started) == 1
    assert started[0].poll() is not None


def test_a_blake2_fingerprint_unpacks_once(
    unar: None, started: list[subprocess.Popen[bytes]]
) -> None:
    fingerprint(DATA / "blake2.cbr")

    assert len(started) == 1


@pytest.mark.parametrize("name", RAR_KINDS)
def test_a_wrong_checksum_is_noticed(name: str, unar: None, tmp_path: Path) -> None:
    """Damage inside compressed data, which only unpacking finds."""
    data = bytearray((DATA / name).read_bytes())
    with rarfile.RarFile(DATA / name) as archive:
        third = archive.infolist()[2]
        offset = third.data_offset + third.compress_size // 2
    data[offset] ^= 0xFF
    path = tmp_path / name
    path.write_bytes(data)

    with open_comic(path) as comic:
        pages = dict(comic.read_pages())

        assert sorted(pages) == list(range(6))
        assert pages[2] is None
        assert pages[0] == page_image_in_kit(0) and pages[1] == page_image_in_kit(1)
        with pytest.raises(UnreadableComic):
            comic.read_page(2)


def page_image_in_kit(number: int) -> bytes:
    with zipfile.ZipFile(DATA / "same-pages.cbz") as archive:
        return archive.read(f"page-0{number + 1}.png")


@pytest.mark.parametrize("make", RAR_MAKERS)
def test_one_bad_page_does_not_stop_the_others_in_a_rar(
    make: Callable[..., Path], tmp_path: Path, unar: None
) -> None:
    path = make(tmp_path / "x.cbr", corrupt=(page_name(1),))

    with open_comic(path) as comic:
        assert dict(comic.read_pages()) == {0: page_image(0), 1: None, 2: page_image(2)}


def folder_rar(make: Callable[..., Path], path: Path) -> Path:
    """Pages inside a folder entry, and in RAR5 one that repeats an earlier page."""
    files: list[tuple[str, bytes | Copy]] = [("book/", b""), ("book/notes.txt", b"notes")]
    files += [(f"book/{name}", data) for name, data in comic_files(3)]
    if make is make_rar5:
        files.append(("book/p4.png", Copy("book/p1.png")))
    return make(path, files=files)


@pytest.mark.parametrize("stored", [True, False])
@pytest.mark.parametrize("make", RAR_MAKERS)
def test_reads_a_rar_with_folders_and_repeated_files(
    make: Callable[..., Path],
    stored: bool,
    tmp_path: Path,
    unar: None,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    if not stored:
        # Send every read through unar, as compressed files are, to check the numbering.
        monkeypatch.setattr(rar, "_is_stored", lambda info: False)
    expected = [page_image(0), page_image(1), page_image(2)]
    if make is make_rar5:
        expected.append(page_image(0))
    same = make_cbz(tmp_path / "x.cbz", files=[(f"p{n}.png", d) for n, d in enumerate(expected)])

    with open_comic(folder_rar(make, tmp_path / "x.cbr")) as comic:
        assert [comic.read_page(n) for n in range(len(comic.pages))] == expected
        assert [data for _, data in sorted(comic.read_pages())] == expected
        assert comic.fingerprint() == fingerprint(same)


def test_read_pages_unpacks_a_rar_with_repeated_files_once(
    tmp_path: Path, unar: None, started: list[subprocess.Popen[bytes]]
) -> None:
    with open_comic(folder_rar(make_rar5, tmp_path / "x.cbr")) as comic:
        assert all(data for _, data in comic.read_pages())

    assert len(started) == 1


def rar_blocks(path: Path) -> list[rarfile.RarInfo]:
    blocks: list[rarfile.RarInfo] = []
    rarfile.RarFile(path, info_callback=blocks.append)
    return blocks


@pytest.mark.parametrize("make", RAR_MAKERS)
def test_cut_rar_is_unreadable(make: Callable[..., Path], tmp_path: Path) -> None:
    full = make(tmp_path / "x.cbr")
    main, first, second = rar_blocks(full)[:3]
    main_end = main.data_offset + main.add_size
    cuts = {
        "inside a file": second.data_offset + second.add_size // 2,
        "between files": first.data_offset + first.add_size,
        "before the first file": main_end,
        "inside the first header": main_end + 7,
        "further inside the first header": main_end + 20,
        "without only the end marker": rar_blocks(full)[-1].header_offset,
    }
    data = full.read_bytes()

    for where, length in cuts.items():
        path = tmp_path / "cut.cbr"
        path.write_bytes(data[:length])
        with pytest.raises(UnreadableComic), open_comic(path):
            pytest.fail(f"opened a RAR cut {where}")


def empty_rar4(folder: Path) -> Path:
    return make_rar4(folder / "x.cbr", files=[])


def empty_rar5(folder: Path) -> Path:
    return make_rar5(folder / "x.cbr", files=[])


def test_an_old_rar_needs_no_end_marker_but_must_not_be_cut_in_a_file(tmp_path: Path) -> None:
    # RAR 2.x never wrote the marker, so only data running past the end shows a cut.
    path = make_rar4(tmp_path / "x.cbr", version=20, end_marker=False)
    with open_comic(path) as comic:
        assert len(comic.pages) == 3

    path.write_bytes(path.read_bytes()[:-10])

    with pytest.raises(UnreadableComic) as error, open_comic(path):
        pass
    assert "cut off" in error.value.reason


@pytest.mark.parametrize("make", [empty_rar4, empty_rar5])
def test_a_rar_listing_no_files_is_unreadable(make: Callable[[Path], Path], tmp_path: Path) -> None:
    with pytest.raises(UnreadableComic) as error, open_comic(make(tmp_path)):
        pass

    assert error.value.reason == "it has no files"


@pytest.mark.parametrize("make", RAR_MAKERS)
@pytest.mark.parametrize("encrypted", ["data", "names"])
def test_encrypted_rar_is_unreadable(
    make: Callable[..., Path], encrypted: str, tmp_path: Path
) -> None:
    path = make(tmp_path / "x.cbr", encrypted=encrypted)
    with rarfile.RarFile(path) as archive:
        assert archive.needs_password()
        assert bool(archive.infolist()) == (encrypted == "data")

    with pytest.raises(UnreadableComic) as error, open_comic(path):
        pass

    assert "password" in error.value.reason


def volume_rar(folder: Path) -> Path:
    return make_rar4(folder / "x.cbr", main_flags=0x0001)


def crowded_rar(folder: Path) -> Path:
    files: list[tuple[str, bytes | Copy]] = [(f"{n}.txt", b"") for n in range(30)]
    return make_rar5(folder / "x.cbr", files=[*files, ("p1.png", page_image(0))])


def bomb_rar(folder: Path) -> Path:
    files: list[tuple[str, bytes | Copy]] = [("p1.png", bytes(900_000))]
    files += [(f"p{n}.png", Copy("p1.png")) for n in range(2, 6)]
    return make_rar5(folder / "x.cbr", files=files)


def garbage_after_rar_signature(folder: Path) -> Path:
    path = folder / "x.cbr"
    path.write_bytes(b"Rar!\x1a\x07\x01\x00" + bytes(range(256)) * 4)
    return path


RAR_BAD_FILES = [
    empty_rar4,
    empty_rar5,
    volume_rar,
    crowded_rar,
    bomb_rar,
    garbage_after_rar_signature,
]


@pytest.mark.parametrize("bad", RAR_BAD_FILES)
def test_bad_rar_files_are_unreadable_with_a_reason(
    bad: Callable[[Path], Path], tmp_path: Path
) -> None:
    with pytest.raises(UnreadableComic) as error, open_comic(bad(tmp_path), SMALL) as comic:
        comic.fingerprint()

    assert error.value.reason


def test_a_rar_without_a_local_copy_is_refused(tmp_path: Path) -> None:
    source = CountingSource(make_rar5(tmp_path / "x.cbr")).source

    with pytest.raises(UnreadableComic) as error, open_comic(source):
        pass

    assert "local" in error.value.reason


def test_a_rar_comment_starts_no_program(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(command: list[str]) -> None:
        raise AssertionError(f"rarfile started {command}")

    path = make_rar4(tmp_path / "x.cbr", comment=True)
    monkeypatch.setattr(rarfile, "custom_popen", refuse)

    with open_comic(path) as comic:
        assert len(comic.pages) == 3


@pytest.mark.parametrize("name", ["-v.cbr", "a *?[1] 'b'.cbr", "@list.cbr"])
def test_a_rar_with_an_awkward_name_opens(name: str, unar: None, tmp_path: Path) -> None:
    path = tmp_path / name
    shutil.copy(DATA / "rar5.cbr", path)
    relative = Path(os.path.relpath(path))

    with open_comic(relative) as comic:
        assert comic.read_page(1) == page_image_in_kit(1)
        assert all(data for _, data in comic.read_pages())


def fake_unar(folder: Path, script: str, monkeypatch: pytest.MonkeyPatch) -> None:
    path = folder / "unar"
    path.write_text(f"#!/bin/sh\n{script}\n")
    path.chmod(0o755)
    monkeypatch.setattr(rar, "UNAR", str(path))


def test_a_program_that_hangs_is_stopped(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    started: list[subprocess.Popen[bytes]],
) -> None:
    fake_unar(tmp_path, "exec sleep 60", monkeypatch)
    monkeypatch.setattr(rar, "UNAR_TIMEOUT", 0.2)

    with open_comic(DATA / "rar5.cbr") as comic:
        assert list(comic.read_pages()) == [(n, None) for n in range(6)]
        with pytest.raises(UnreadableComic):
            comic.read_page(0)

    assert len(started) == 2
    assert all(process.poll() is not None for process in started)


def test_closing_early_stops_the_program(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    started: list[subprocess.Popen[bytes]],
) -> None:
    page = tmp_path / "page"
    page.write_bytes(page_image_in_kit(0))
    fake_unar(tmp_path, f'cat "{page}"; exec sleep 60', monkeypatch)

    with open_comic(DATA / "rar5.cbr") as comic:
        pages = comic.read_pages()
        assert next(pages) == (0, page_image_in_kit(0))
        pages.close()  # type: ignore[attr-defined]

    assert started[0].poll() is not None


def test_a_missing_unar_is_not_blamed_on_the_comic(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rar, "UNAR", "no-such-unar")

    with open_comic(DATA / "rar5.cbr") as comic, pytest.raises(MissingToolError):
        list(comic.read_pages())


@pytest.mark.parametrize("make", RAR_MAKERS)
def test_a_rar_that_goes_away_is_not_called_damaged(
    make: Callable[..., Path], tmp_path: Path, unar: None
) -> None:
    for read in (lambda c: c.read_page(0), lambda c: list(c.read_pages())):
        path = make(tmp_path / "x.cbr")
        with open_comic(path) as comic:
            path.unlink()
            with pytest.raises(FileNotFoundError):
                read(comic)


def test_a_compressed_rar_that_goes_away_is_not_called_damaged(unar: None, tmp_path: Path) -> None:
    for read in (lambda c: c.read_page(0), lambda c: list(c.read_pages())):
        path = tmp_path / "x.cbr"
        shutil.copy(DATA / "rar5.cbr", path)
        with open_comic(path) as comic:
            path.unlink()
            with pytest.raises(FileNotFoundError):
                read(comic)


def test_closing_the_reader_stops_an_unfinished_read_pages(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    started: list[subprocess.Popen[bytes]],
) -> None:
    page = tmp_path / "page"
    page.write_bytes(page_image_in_kit(0))
    fake_unar(tmp_path, f'cat "{page}"; exec sleep 60', monkeypatch)
    before = threading.active_count()

    with open_comic(DATA / "rar5.cbr") as comic:
        rar_pages = comic.read_pages()
        next(rar_pages)
    with open_comic(make_cb7(tmp_path / "x.cb7", pages=12)) as comic:
        seven_zip_pages = comic.read_pages()
        next(seven_zip_pages)

    assert started[0].poll() is not None
    assert threading.active_count() == before


def test_a_hang_while_reading_page_by_page_is_not_waited_out_for_every_page(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    started: list[subprocess.Popen[bytes]],
) -> None:
    # The whole-archive run gives nothing, then every single-file run hangs.
    fake_unar(tmp_path, 'case "$*" in *-indexes*) exec sleep 60;; esac', monkeypatch)
    monkeypatch.setattr(rar, "UNAR_TIMEOUT", 0.2)

    with open_comic(DATA / "rar5.cbr") as comic:
        assert list(comic.read_pages()) == [(n, None) for n in range(6)]

    assert len(started) == 2
