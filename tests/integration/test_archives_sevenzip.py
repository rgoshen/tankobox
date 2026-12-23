"""Reading 7Z comics."""

import bz2
import lzma
import threading
import tracemalloc
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

import py7zr
import pytest

from archive_support import (
    SMALL,
    fingerprint,
)
from factories import (
    make_7z_with_packed_header,
    make_cb7,
    make_cbz,
    make_raw_7z,
    page_image,
    sevenzip_number,
)
from tankobox.application.ports.comics import Limits, UnreadableComic
from tankobox.domain.comic import ComicFormat
from tankobox.infrastructure.archives import open_comic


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


BAD_FILES = [
    encrypted_7z,
    encrypted_7z_names,
    truncated_7z,
    bomb_7z,
    crowded_7z,
]


@pytest.mark.parametrize("bad", BAD_FILES)
def test_bad_files_are_unreadable_with_a_reason(
    bad: Callable[[Path], Path], tmp_path: Path
) -> None:
    with pytest.raises(UnreadableComic) as error, open_comic(bad(tmp_path), SMALL) as comic:
        comic.fingerprint()

    assert error.value.reason


UNSUPPORTED = "it uses a kind of 7Z compression that is not supported"
# What a bomb in these tests really unpacks to, and the most that reading one may hold.
BOMB = 64 * 1024**2
CEILING = 24 * 1024**2  # an LZMA2 dictionary alone is 16 MiB


@contextmanager
def held_below(ceiling: int) -> Iterator[None]:
    tracemalloc.start()
    try:
        yield
    finally:
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
    assert peak < ceiling, f"{peak:,} bytes held"


def lzma_raw(data: bytes, filter_id: int) -> bytes:
    return lzma.compress(data, format=lzma.FORMAT_RAW, filters=[{"id": filter_id}])


def py7zr_packed(filter_id: int, data: bytes, *args: object) -> bytes:
    compressor = py7zr.compressor.algorithm_class_map[filter_id][0](*args)
    return bytes(compressor.compress(data)) + bytes(compressor.flush())


def lzma_properties(filter_id: int) -> bytes:
    spec = {"id": filter_id, "preset": 6}
    return lzma._encode_filter_properties(spec)  # type: ignore[attr-defined, no-any-return]


# Method id, coder properties, and how to compress for it.
ALLOWED_HEADERS = {
    "copy": (b"\x00", b"", bytes),
    "lzma": (
        b"\x03\x01\x01",
        lzma_properties(lzma.FILTER_LZMA1),
        lambda data: lzma_raw(data, lzma.FILTER_LZMA1),
    ),
    "lzma2": (
        b"\x21",
        lzma_properties(lzma.FILTER_LZMA2),
        lambda data: lzma_raw(data, lzma.FILTER_LZMA2),
    ),
    "bzip2": (b"\x04\x02\x02", b"", bz2.compress),
}
REFUSED_HEADERS = {
    "zstandard": (
        b"\x04\xf7\x11\x01",
        b"\x01\x05\x00",
        lambda data: py7zr_packed(py7zr.FILTER_ZSTD, data, 3),
    ),
    "deflate": (b"\x04\x01\x08", b"", lambda data: py7zr_packed(py7zr.FILTER_DEFLATE, data)),
    "deflate64": (
        b"\x04\x01\x09",
        b"",
        lambda data: py7zr_packed(py7zr.properties.FILTER_DEFLATE64, data),
    ),
    "brotli": (
        b"\x04\xf7\x11\x02",
        b"\x01\x00\x0b",
        lambda data: py7zr_packed(py7zr.FILTER_BROTLI, data, 11),
    ),
    "ppmd": (
        b"\x03\x04\x01",
        b"\x06\x00\x00\x00\x01\x00\x00",
        lambda data: py7zr_packed(py7zr.FILTER_PPMD, data, b"\x06\x00\x00\x00\x01\x00\x00"),
    ),
}


@pytest.mark.parametrize("name", ALLOWED_HEADERS)
def test_a_header_that_lies_about_its_size_unpacks_no_further(name: str, tmp_path: Path) -> None:
    method, properties, compress = ALLOWED_HEADERS[name]
    path = make_7z_with_packed_header(
        tmp_path / "x.cb7", method, compress(bytes(BOMB)), 100, properties
    )

    with held_below(CEILING), pytest.raises(UnreadableComic) as error:
        open_comic(path)

    assert error.value.reason == "the CB7 file is damaged"


@pytest.mark.parametrize("name", REFUSED_HEADERS)
def test_a_header_compressed_without_a_bound_is_refused(name: str, tmp_path: Path) -> None:
    method, properties, compress = REFUSED_HEADERS[name]
    path = make_7z_with_packed_header(
        tmp_path / "x.cb7", method, compress(bytes(BOMB)), 100, properties
    )

    with held_below(CEILING), pytest.raises(UnreadableComic) as error:
        open_comic(path)

    assert error.value.reason == UNSUPPORTED


def lying_7z(path: Path, filters: list[dict[str, int]], monkeypatch: pytest.MonkeyPatch) -> Path:
    """One page of ``BOMB`` zeros that the index says is 5,000 bytes."""
    with monkeypatch.context() as patch:
        patch.setattr(
            py7zr.compressor.SevenZipCompressor,
            "unpacksizes",
            property(lambda self: [5_000] * len(self.coders)),
        )
        return make_cb7(path, files=[("p1.png", bytes(BOMB))], filters=filters)


ALLOWED_FILTERS = {
    "copy": [{"id": py7zr.FILTER_COPY}],
    "lzma": [{"id": lzma.FILTER_LZMA1, "preset": 6}],
    "lzma2": [{"id": lzma.FILTER_LZMA2, "preset": 6}],
    "bzip2": [{"id": py7zr.FILTER_BZIP2}],
    "delta": [{"id": lzma.FILTER_DELTA}, {"id": lzma.FILTER_LZMA2, "preset": 6}],
    "bcj": [{"id": lzma.FILTER_X86}, {"id": lzma.FILTER_LZMA2, "preset": 6}],
    "bcj lzma": [{"id": lzma.FILTER_X86}, {"id": lzma.FILTER_LZMA1, "preset": 6}],
}
for _name, _filter in [
    ("arm", lzma.FILTER_ARM),
    ("armthumb", lzma.FILTER_ARMTHUMB),
    ("powerpc", lzma.FILTER_POWERPC),
    ("sparc", lzma.FILTER_SPARC),
]:
    ALLOWED_FILTERS[_name] = [{"id": _filter}, {"id": lzma.FILTER_LZMA2, "preset": 6}]
# Here the filter is undone by pybcj rather than liblzma.
ALLOWED_FILTERS["bcj bzip2"] = [{"id": lzma.FILTER_X86}, {"id": py7zr.FILTER_BZIP2}]
REFUSED_FILTERS = {
    "zstandard": [{"id": py7zr.FILTER_ZSTD}],
    "deflate": [{"id": py7zr.FILTER_DEFLATE}],
    "deflate64": [{"id": py7zr.properties.FILTER_DEFLATE64}],
    "brotli": [{"id": py7zr.FILTER_BROTLI}],
    "ppmd": [{"id": py7zr.FILTER_PPMD}],
}


@pytest.mark.parametrize("name", ALLOWED_FILTERS)
def test_a_page_that_lies_about_its_size_unpacks_no_further(
    name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = lying_7z(tmp_path / "x.cb7", ALLOWED_FILTERS[name], monkeypatch)

    with held_below(CEILING), open_comic(path, SMALL) as comic:
        ((_, data),) = comic.read_pages()

        # Only the declared bytes come out, and here they pass for the page.
        assert data is None or len(data) == 5_000


@pytest.mark.parametrize("name", REFUSED_FILTERS)
def test_pages_compressed_without_a_bound_are_refused(
    name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = lying_7z(tmp_path / "x.cb7", REFUSED_FILTERS[name], monkeypatch)

    with held_below(CEILING), pytest.raises(UnreadableComic) as error:
        open_comic(path, SMALL)

    assert error.value.reason == UNSUPPORTED


@pytest.mark.parametrize("name", ALLOWED_FILTERS)
def test_every_allowed_method_reads(name: str, tmp_path: Path) -> None:
    path = make_cb7(tmp_path / "x.cb7", filters=ALLOWED_FILTERS[name])

    with open_comic(path) as comic:
        assert dict(comic.read_pages()) == {n: page_image(n) for n in range(3)}


def header_declaring_files(count: int) -> bytes:
    """A header for ``count`` empty files, which compresses to almost nothing."""
    bits = (count + 7) // 8
    empty = b"\x0e" + sevenzip_number(bits) + b"\xff" * bits
    # py7zr wants a byte of header left for every file it is told about.
    padding = b"\x19" + sevenzip_number(count) + bytes(count)
    return b"\x01\x05" + sevenzip_number(count) + empty + padding + b"\x00\x00"


def test_too_many_files_are_refused_before_they_are_listed(tmp_path: Path) -> None:
    header = header_declaring_files(300_000)
    method, properties, compress = ALLOWED_HEADERS["lzma2"]
    path = make_7z_with_packed_header(
        tmp_path / "x.cb7", method, compress(header), len(header), properties
    )

    with held_below(CEILING), pytest.raises(UnreadableComic) as error:
        open_comic(path, SMALL)

    assert error.value.reason == "it holds too many files"


def test_too_many_folders_are_refused(tmp_path: Path) -> None:
    folders = 1_000
    coder = sevenzip_number(1) + b"\x01\x00"
    unpack_info = b"\x07\x0b" + sevenzip_number(folders) + b"\x00" + coder * folders
    sizes = b"\x0c" + sevenzip_number(1) * folders + b"\x00"
    path = make_raw_7z(tmp_path / "x.cb7", b"\x01\x04" + unpack_info + sizes + b"\x00\x00")

    with pytest.raises(UnreadableComic) as error:
        open_comic(path, SMALL)

    assert error.value.reason == "it holds too many files"


@pytest.mark.parametrize("packed", [True, False])
def test_a_header_larger_than_allowed_is_refused(packed: bool, tmp_path: Path) -> None:
    header = header_declaring_files(300_000)
    method, properties, compress = ALLOWED_HEADERS["lzma2"]
    if packed:
        path = make_7z_with_packed_header(
            tmp_path / "x.cb7", method, compress(header), len(header), properties
        )
    else:
        path = make_raw_7z(tmp_path / "x.cb7", header)

    with held_below(CEILING), pytest.raises(UnreadableComic) as error:
        open_comic(path, Limits(max_index_bytes=100_000))

    assert error.value.reason == "its index is too large"
