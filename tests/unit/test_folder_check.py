"""The quick check: what the comics on record and the files in a new folder say of each other."""

from dataclasses import dataclass

from tankobox.domain.comic import FileStatus
from tankobox.domain.folder_check import Comparison, compare_folder, digest
from tankobox.domain.scan_plan import KnownComic


@dataclass(frozen=True)
class Found:
    """A file as the storage lists it."""

    relative_path: str
    size: int
    mtime_ns: int = 0


def comic(
    comic_id: int,
    path: str,
    size: int,
    status: FileStatus = FileStatus.PRESENT,
    mtime_ns: int = 1,
) -> KnownComic:
    return KnownComic(comic_id, path, path, size, mtime_ns, status)


def test_a_file_at_its_path_with_its_size_is_found_whatever_its_time() -> None:
    found = [Found("a.cbz", 100, 999)]
    assert compare_folder([comic(1, "a.cbz", 100, mtime_ns=5)], found) == Comparison(1, [], [])


def test_a_path_holding_other_pages_is_missing_and_its_file_unmatched() -> None:
    found = [Found("a.cbz", 200, 5)]
    assert compare_folder([comic(1, "a.cbz", 100)], found) == Comparison(1, [1], found)


def test_a_gone_path_is_missing() -> None:
    known = [comic(1, "a.cbz", 100), comic(2, "b.cbz", 50)]
    assert compare_folder(known, []) == Comparison(2, [1, 2], [])


def test_a_file_at_a_missing_comic_s_path_comes_back_with_it() -> None:
    # The scan gives a missing comic back with its progress, so a folder holding
    # its file holds the comic: it counts in the total, and is not a new file.
    known = [comic(1, "a.cbz", 100, FileStatus.MISSING), comic(2, "b.cbz", 50)]
    found = [Found("a.cbz", 100, 5), Found("c.cbz", 7, 5)]
    assert compare_folder(known, found) == Comparison(2, [2], [found[1]])


def test_a_parked_path_is_compared_by_the_path_its_file_would_have() -> None:
    # A move displaces a comic under a path no file can have; the folder that
    # holds its own file finds it.
    known = [comic(7, "/7/a.cbz", 100)]
    assert compare_folder(known, [Found("a.cbz", 100)]) == Comparison(1, [], [])


def test_a_file_answering_both_a_missing_and_an_alive_comic_is_the_alive_one_s() -> None:
    known = [comic(1, "a.cbz", 100, FileStatus.MISSING), comic(2, "a.cbz", 100)]
    assert compare_folder(known, [Found("a.cbz", 100)]) == Comparison(1, [], [])


def test_no_comics_gives_nothing_total() -> None:
    assert compare_folder([], []) == Comparison(0, [], [])
    found = [Found("a.cbz", 1)]
    assert compare_folder([], found) == Comparison(0, [], found)


def test_a_new_file_is_unmatched_beside_the_found() -> None:
    found = [Found("a.cbz", 100), Found("new.cbz", 9)]
    known = [comic(1, "a.cbz", 100)]
    assert compare_folder(known, found) == Comparison(1, [], [found[1]])


def test_missing_ids_come_sorted() -> None:
    known = [comic(9, "i.cbz", 1), comic(3, "c.cbz", 2)]
    assert compare_folder(known, []).missing == [3, 9]


def test_digest_ignores_order_and_time() -> None:
    one, two = comic(1, "a.cbz", 100, mtime_ns=5), comic(2, "b.cbz", 50, mtime_ns=6)
    assert digest([one, two]) == digest([two, one])
    assert digest([comic(1, "a.cbz", 100, mtime_ns=999), two]) == digest([one, two])


def test_digest_changes_with_an_added_comic_a_path_a_size_or_a_status() -> None:
    one, two = comic(1, "a.cbz", 100), comic(2, "b.cbz", 50)
    assert digest([one, two]) != digest([one, two, comic(3, "c.cbz", 7)])
    assert digest([one, two]) != digest([comic(1, "z.cbz", 100), two])
    assert digest([one, two]) != digest([comic(1, "a.cbz", 101), two])
    assert digest([one, two]) != digest([comic(1, "a.cbz", 100, FileStatus.MISSING), two])
