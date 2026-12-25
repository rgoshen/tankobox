"""Reading ZIP comics."""

import struct
import tracemalloc
import zipfile
import zlib
from collections.abc import Callable
from pathlib import Path

import pytest

from archive_support import (
    SMALL,
    CountingSource,
    set_zip_field,
)
from factories import (
    make_cbz,
    make_folder,
    make_zip_with_raw_names,
    page_image,
    page_name,
)
from tankobox.application.ports.comics import ComicSource, Limits, UnreadableComic
from tankobox.domain.comic import ComicFormat
from tankobox.infrastructure.archives import open_comic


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


def zip_without_images(folder: Path) -> Path:
    return make_cbz(folder / "x.cbz", files=[("readme.txt", b"hello")])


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


BAD_FILES = [
    truncated_zip,
    truncated_zip_holding_a_zip,
    zip_without_images,
    encrypted_zip,
    too_many_entries,
    zip_bomb,
    oversized_page,
    bzip2_zip,
    garbage_after_zip_signature,
]


@pytest.mark.parametrize("bad", BAD_FILES)
def test_bad_files_are_unreadable_with_a_reason(
    bad: Callable[[Path], Path], tmp_path: Path
) -> None:
    with pytest.raises(UnreadableComic) as error, open_comic(bad(tmp_path), SMALL) as comic:
        comic.fingerprint()

    assert error.value.reason


# Full-width digits, and a character whose second Shift-JIS byte is a backslash.
JAPANESE = ["２.png", "１０.png", "表紙.png"]  # noqa: RUF001


@pytest.mark.parametrize("encoding", ["utf-8", "cp932"])
def test_names_without_the_utf8_mark_read_like_names_with_it(encoding: str, tmp_path: Path) -> None:
    files = [(name, page_image(n)) for n, name in enumerate(JAPANESE)]
    marked = make_cbz(tmp_path / "a.cbz", files=files)
    unmarked = make_zip_with_raw_names(
        tmp_path / "b.cbz", [(name.encode(encoding), data) for name, data in files]
    )

    with open_comic(marked) as expected, open_comic(unmarked) as comic:
        assert comic.pages == expected.pages
        assert comic.fingerprint() == expected.fingerprint()
        assert comic.read_page(0) == expected.read_page(0)


def test_a_name_that_is_neither_is_read_as_cp437(tmp_path: Path) -> None:
    # 0x81 0x20 is not UTF-8, and no Shift-JIS character.
    path = make_zip_with_raw_names(tmp_path / "x.cbz", [(b"\x81 1.png", page_image(0))])

    with open_comic(path) as comic:
        assert comic.pages == ["ü 1.png"]


def test_the_unicode_path_field_wins_over_the_name_bytes(tmp_path: Path) -> None:
    info = zipfile.ZipInfo("p1.png")
    name = "表.png".encode()
    info.extra = struct.pack("<HHBL", 0x7075, 5 + len(name), 1, zlib.crc32(b"p1.png")) + name
    path = tmp_path / "x.cbz"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(info, page_image(0))

    with open_comic(path) as comic:
        assert comic.pages == ["表.png"]


def many_entries(folder: Path, count: int) -> Path:
    path = folder / "x.cbz"
    with zipfile.ZipFile(path, "w") as archive:
        for n in range(count):
            archive.writestr(f"{n}.png", b"")
    return path


def refusal_and_peak(path: Path, limits: Limits) -> tuple[str, int]:
    tracemalloc.start()
    try:
        with pytest.raises(UnreadableComic) as error:
            open_comic(path, limits)
        return error.value.reason, tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


# 70,000 entries is more than the plain end record can count, so the ZIP64 one is used.
@pytest.mark.parametrize("count", [50_000, 70_000])
def test_too_many_zip_entries_are_refused_before_they_are_listed(
    count: int, tmp_path: Path
) -> None:
    reason, peak = refusal_and_peak(many_entries(tmp_path, count), SMALL)

    assert reason == "it holds too many files"
    assert peak < 2 * 1024**2


def test_an_end_record_that_understates_the_count_is_not_trusted(tmp_path: Path) -> None:
    path = many_entries(tmp_path, 5_000)
    data = bytearray(path.read_bytes())
    end = data.rindex(b"PK\x05\x06")
    data[end + 8 : end + 12] = struct.pack("<HH", 1, 1)
    path.write_bytes(data)

    reason, peak = refusal_and_peak(path, Limits(max_entries=20, max_index_bytes=100_000))

    assert reason == "its index is too large"
    assert peak < 2 * 1024**2


def test_a_local_zip_may_hold_data_its_index_no_longer_lists(tmp_path: Path) -> None:
    path = make_cbz(tmp_path / "x.cbz", files=[("old.txt", b"old"), ("p1.png", page_image(0))])
    with zipfile.ZipFile(path, "a") as archive:
        del archive.NameToInfo["old.txt"]
        del archive.filelist[0]
        archive._didModify = True  # type: ignore[attr-defined]

    with open_comic(path) as comic:
        assert comic.pages == ["p1.png"]
    # A cloud file must start with its first listed file.
    with pytest.raises(UnreadableComic):
        open_comic(ComicSource(path.name, lambda: path.open("rb"), None))
