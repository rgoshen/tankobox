"""Reading 7Z comics."""

import threading
from collections.abc import Callable
from pathlib import Path

import py7zr
import pytest

from archive_support import (
    SMALL,
    fingerprint,
)
from factories import (
    make_cb7,
    make_cbz,
    page_image,
)
from tankobox.domain.comic import ComicFormat
from tankobox.infrastructure.archives import (
    UnreadableComic,
    open_comic,
)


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
