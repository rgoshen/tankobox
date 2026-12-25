"""How comics are listed, and the rules of reading progress."""

from datetime import UTC, datetime

import pytest

from tankobox.domain.browsing import (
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
    assert [sort.value for sort in Sort] == ["series", "title", "added", "last_read"]
    assert [order.value for order in Order] == ["asc", "desc"]


@pytest.mark.parametrize(
    ("sort", "order"),
    [
        (Sort.SERIES, Order.ASC),
        (Sort.TITLE, Order.ASC),
        (Sort.ADDED, Order.DESC),
        (Sort.LAST_READ, Order.DESC),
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
) -> ProgressRecord | None:
    return next_progress(
        stored,
        page_count,
        page=page,
        finished=finished,
        reader=reader,
        sequence=sequence,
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
    assert report(None, 9) == ProgressRecord(9, True, NOW, None, None)
    assert report(None, 40) == ProgressRecord(9, True, NOW, None, None)
    assert report(None, 8) == ProgressRecord(8, False, NOW, None, None)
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
    assert shown_progress(record(page=7), page_count) == Progress(page, False, BEFORE)
