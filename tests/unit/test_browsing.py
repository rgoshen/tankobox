"""How comics are listed, and the rules of reading progress."""

from datetime import UTC, datetime, timedelta

import pytest

from tankobox.domain.browsing import (
    LONGEST_AGO,
    Order,
    Progress,
    ProgressRecord,
    Sort,
    Status,
    next_progress,
    shown_progress,
    sort_order,
)

BEFORE = datetime(2026, 1, 1, tzinfo=UTC)
NOW = datetime(2026, 2, 1, tzinfo=UTC)


def test_the_names_the_api_uses() -> None:
    assert [status.value for status in Status] == [
        "unread",
        "in_progress",
        "read",
        "missing",
        "unreadable",
    ]
    assert [sort.value for sort in Sort] == [
        "series",
        "title",
        "added",
        "last_read",
        "status_changed",
    ]
    assert [order.value for order in Order] == ["asc", "desc"]


@pytest.mark.parametrize(
    ("sort", "order"),
    [
        (Sort.SERIES, Order.ASC),
        (Sort.TITLE, Order.ASC),
        (Sort.ADDED, Order.DESC),
        (Sort.LAST_READ, Order.DESC),
        (Sort.STATUS_CHANGED, Order.DESC),
    ],
)
def test_the_newest_come_first_unless_an_order_is_asked_for(sort: Sort, order: Order) -> None:
    assert sort_order(sort, None) is order
    for asked in Order:
        assert sort_order(sort, asked) is asked


def record(
    page: int = 2,
    finished: bool = False,
    reader: str | None = "tab",
    sequence: int | None = 5,
) -> ProgressRecord:
    return ProgressRecord(page, finished, BEFORE, reader, sequence)


def report(
    stored: ProgressRecord | None,
    page: int,
    finished: bool | None = None,
    page_count: int | None = 10,
    reader: str | None = None,
    sequence: int | None = None,
    age: timedelta | None = None,
    after: int = 0,
) -> ProgressRecord | None:
    return next_progress(
        stored,
        page_count,
        page=page,
        finished=finished,
        reader=reader,
        sequence=sequence,
        age=age,
        after=after,
        now=NOW,
    )


@pytest.mark.parametrize("sequence", [4, 5])
def test_a_report_no_newer_than_the_last_changes_nothing(sequence: int) -> None:
    assert report(record(), 3, reader="tab", sequence=sequence) is None


@pytest.mark.parametrize(
    ("reader", "sequence"), [("tab", 6), ("other", 0), (None, 1), ("tab", None), (None, None)]
)
def test_any_other_report_is_taken(reader: str | None, sequence: int | None) -> None:
    taken = report(record(), 3, reader=reader, sequence=sequence)

    assert taken is not None and (taken.last_page, taken.last_read_at) == (3, NOW)


def test_a_report_that_says_nothing_of_its_order_keeps_the_last_ones() -> None:
    for reader, sequence in [("other", None), (None, 9), (None, None)]:
        taken = report(record(), 3, reader=reader, sequence=sequence)
        assert taken is not None and (taken.reader, taken.sequence) == ("tab", 5)
    first = report(None, 3, reader="tab", sequence=0)
    assert first is not None and (first.reader, first.sequence) == ("tab", 0)


def test_the_last_page_finishes_a_comic_for_good() -> None:
    assert report(None, 9) == ProgressRecord(9, True, NOW, None, None, NOW)
    assert report(None, 40) == ProgressRecord(9, True, NOW, None, None, NOW)
    assert report(None, 8) == ProgressRecord(8, False, NOW, None, None, NOW)
    again = report(record(finished=True), 0)
    assert again is not None and again.finished


@pytest.mark.parametrize("finished", [True, False])
def test_saying_whether_it_is_finished_overrides_the_page(finished: bool) -> None:
    for page, before in [(9, False), (0, True)]:
        taken = report(record(finished=before), page, finished)
        assert taken is not None and taken.finished is finished


@pytest.mark.parametrize("page_count", [None, 0])
def test_an_unknown_page_count_neither_moves_the_page_nor_finishes(
    page_count: int | None,
) -> None:
    taken = report(None, 40, page_count=page_count)

    assert taken is not None and (taken.last_page, taken.finished) == (40, False)


@pytest.mark.parametrize(("page_count", "page"), [(10, 7), (3, 2), (None, 7), (0, 7)])
def test_a_stored_page_past_the_end_is_shown_on_the_last(page_count: int | None, page: int) -> None:
    assert shown_progress(record(page=7), page_count) == Progress(page, False, BEFORE, None)


@pytest.mark.parametrize(
    ("before", "page", "finished", "changed"),
    [
        # Never opened is unread, which the first page still is.
        (None, 0, None, False),
        (None, 3, None, True),
        (None, 9, None, True),
        (None, 0, True, True),
        (None, 0, False, False),
        # Turning pages within a status leaves its time alone.
        ((2, False), 3, None, False),
        ((2, False), 0, None, True),
        ((2, False), 9, None, True),
        ((0, False), 1, None, True),
        ((9, True), 3, None, False),
        ((9, True), 9, True, False),
        ((9, True), 9, False, True),
        # Marked unread where it stands on the first page, and marked again.
        ((0, False), 0, False, False),
    ],
)
def test_the_time_of_the_status_moves_only_when_the_status_does(
    before: tuple[int, bool] | None, page: int, finished: bool | None, changed: bool
) -> None:
    stored = None
    if before:
        stored = ProgressRecord(before[0], before[1], BEFORE, None, None, BEFORE)

    taken = report(stored, page, finished)

    assert taken is not None
    assert taken.status_changed_at == (NOW if changed else stored and BEFORE)


HOUR = timedelta(hours=1)
# Older than BEFORE, so that whatever is stored was stored since.
OLD = NOW - BEFORE + HOUR


def test_a_place_reached_before_the_stored_one_changes_nothing() -> None:
    for reader in ("other", None):
        assert report(record(), 3, reader=reader, sequence=9, age=OLD) is None
    assert report(record(), 3, reader="tab", sequence=9, age=OLD, after=4) is not None
    assert report(record(), 3, reader="tab", sequence=9, age=OLD, after=5) is None


def test_a_clock_set_back_since_says_nothing_of_what_is_newer() -> None:
    ahead = ProgressRecord(2, False, NOW + HOUR, "tab", 5)

    taken = report(ahead, 3, reader="other", sequence=0, age=HOUR)

    assert taken is not None and taken.last_read_at == NOW - HOUR


def test_a_record_is_dated_when_its_place_was_reached() -> None:
    taken = report(None, 3, age=HOUR)
    assert taken is not None and taken.last_read_at == NOW - HOUR
    long = report(None, 3, age=timedelta(days=400))
    assert long is not None and long.last_read_at == NOW - LONGEST_AGO
    just = ProgressRecord(2, False, NOW - HOUR, "tab", 5)
    newer = report(just, 3, reader="tab", sequence=9, age=2 * HOUR, after=4)
    assert newer is not None and newer.last_read_at == NOW - HOUR


def test_a_mark_that_names_no_reader_takes_the_name_away() -> None:
    taken = report(record(), 0, False)

    assert taken is not None and (taken.reader, taken.sequence) == (None, None)


def test_a_status_is_dated_when_its_place_was_reached() -> None:
    taken = report(None, 3, age=HOUR)

    assert taken is not None and taken.status_changed_at == NOW - HOUR
