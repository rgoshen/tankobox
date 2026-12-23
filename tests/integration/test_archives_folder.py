"""Reading folders of images."""

from collections.abc import Callable
from pathlib import Path

import pytest

from archive_support import (
    SMALL,
)
from factories import (
    make_folder,
    page_image,
    page_name,
)
from tankobox.application.ports.comics import UnreadableComic
from tankobox.domain.comic import ComicFormat
from tankobox.infrastructure.archives import open_comic


def empty_folder(folder: Path) -> Path:
    path = folder / "x"
    path.mkdir()
    return path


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


def test_a_folder_page_that_is_gone_is_not_called_damaged(tmp_path: Path) -> None:
    folder = make_folder(tmp_path / "x")
    with open_comic(folder) as comic:
        (folder / page_name(1)).unlink()

        with pytest.raises(FileNotFoundError):
            list(comic.read_pages())


BAD_FILES = [
    empty_folder,
]


@pytest.mark.parametrize("bad", BAD_FILES)
def test_bad_files_are_unreadable_with_a_reason(
    bad: Callable[[Path], Path], tmp_path: Path
) -> None:
    with pytest.raises(UnreadableComic) as error, open_comic(bad(tmp_path), SMALL) as comic:
        comic.fingerprint()

    assert error.value.reason
