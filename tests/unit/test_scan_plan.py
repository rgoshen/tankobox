from dataclasses import dataclass

import pytest

from tankobox.domain.comic import FileStatus
from tankobox.domain.scan_plan import (
    KnownComic,
    match_moves,
    may_be_marked,
    needs_confirmation,
    plan_scan,
)


@dataclass(frozen=True)
class Found:
    relative_path: str
    disk_path: str
    size: int = 100
    mtime_ns: int = 5


def comic(number: int, status: FileStatus = FileStatus.PRESENT) -> KnownComic:
    path = f"{number}.cbz"
    return KnownComic(number, path, path, 100, 5, status)


def known(count: int) -> list[KnownComic]:
    return [comic(number) for number in range(count)]


def found(*numbers: int) -> list[Found]:
    return [Found(f"{number}.cbz", f"{number}.cbz") for number in numbers]


def test_unchanged_files_are_skipped() -> None:
    plan = plan_scan(known(3), found(0, 1, 2), root_ok=True)

    assert (plan.offline, plan.to_read, plan.vanished) == (False, [], [])


def test_new_changed_unreadable_and_returning_files_are_read() -> None:
    stored = [comic(0), comic(1), comic(2, FileStatus.UNREADABLE), comic(3, FileStatus.MISSING)]
    files = [Found("0.cbz", "0.cbz", size=101), Found("1.cbz", "1.cbz", mtime_ns=6)]
    files += found(2, 3, 4)

    assert plan_scan(stored, files, root_ok=True).to_read == files


def test_only_comics_that_were_there_vanish() -> None:
    stored = [comic(0), comic(1, FileStatus.UNREADABLE), comic(2, FileStatus.MISSING), comic(3)]

    assert plan_scan(stored, found(3), root_ok=True).vanished == [0, 1]


def test_empty_root_that_had_comics_is_offline() -> None:
    assert plan_scan(known(5), [], root_ok=True).offline


def test_an_empty_root_with_nothing_to_lose_is_not_offline() -> None:
    assert not plan_scan([], [], root_ok=True).offline
    assert not plan_scan([comic(1, FileStatus.MISSING)], [], root_ok=True).offline


def test_an_unreadable_root_is_offline_and_changes_nothing() -> None:
    plan = plan_scan(known(2), found(0), root_ok=False)

    assert (plan.offline, plan.to_read, plan.vanished) == (True, [], [])


@pytest.mark.parametrize(
    "total, gone, confirm",
    [(100, 21, True), (100, 20, False), (20, 9, False), (20, 10, True)],
)
def test_mass_disappearance_needs_confirmation(total: int, gone: int, confirm: bool) -> None:
    assert needs_confirmation(total, gone) is confirm


def comics(start: int, stop: int) -> set[int]:
    return set(range(start, stop))


@pytest.mark.parametrize(
    "total, gone, waiting, approved, marked",
    [
        (100, comics(0, 30), set(), set(), set()),
        (100, comics(0, 30), comics(0, 30), comics(0, 30), comics(0, 30)),
        (100, comics(0, 29), comics(0, 30), comics(0, 30), comics(0, 29)),
        # One more than was approved, too few to ask about.
        (100, comics(0, 31), comics(0, 30), comics(0, 30), comics(0, 31)),
        # Others than were approved, enough to ask about again.
        (30, comics(12, 24), comics(0, 12), comics(0, 12), set()),
        (100, comics(0, 30) | comics(50, 80), comics(0, 30), comics(0, 30), comics(0, 30)),
        # Comics added since must not talk a waiting scan into marking them.
        (600, comics(0, 100), comics(0, 100), set(), set()),
        # Enough came back that it would never have asked.
        (100, comics(0, 9), comics(0, 30), set(), comics(0, 9)),
        (100, comics(0, 5), set(), set(), comics(0, 5)),
    ],
    ids=[
        "asks",
        "approved",
        "some came back",
        "one more",
        "different ones",
        "approved and many new",
        "grown library",
        "mostly came back",
        "few",
    ],
)
def test_marking_missing_waits_for_the_user(
    total: int, gone: set[int], waiting: set[int], approved: set[int], marked: set[int]
) -> None:
    assert may_be_marked(total, gone, waiting, approved) == marked


@pytest.mark.parametrize("count", [1, 9, 10])
def test_after_a_move_only_confirmed_comics_are_marked(count: int) -> None:
    gone = set(range(count))
    assert may_be_marked(500, gone, set(), set(), only_confirmed=True) == set()
    assert may_be_marked(500, gone, {0}, {0}, only_confirmed=True) == {0}


def test_move_needs_exactly_one_missing_match() -> None:
    assert match_moves({"b.cbz": "f1"}, {7: "f1"}, {}) == {"b.cbz": 7}
    assert match_moves({"b.cbz": "f1"}, {}, {7: "f1"}) == {"b.cbz": 7}
    assert match_moves({"b.cbz": "f1"}, {7: "f1", 8: "f1"}, {}) == {}
    assert match_moves({"b.cbz": "f1"}, {}, {7: "f1", 8: "f1"}) == {}
    assert match_moves({"b.cbz": "f1", "c.cbz": "f1"}, {7: "f1"}, {}) == {}


def test_a_comic_that_left_in_this_scan_comes_before_an_older_missing_one() -> None:
    assert match_moves({"c": "f1"}, {8: "f1"}, {7: "f1"}) == {"c": 8}
    # Two that left are no move, and the older one is not turned to instead.
    assert match_moves({"c": "f1"}, {8: "f1", 9: "f1"}, {7: "f1"}) == {}
    assert match_moves({"c": "f1", "d": "f1"}, {8: "f1"}, {7: "f1"}) == {}


def test_swapped_files_are_matched_both_ways() -> None:
    assert match_moves({"a": "f2", "b": "f1"}, {1: "f1", 2: "f2"}, {}) == {"a": 2, "b": 1}
