"""How comics are listed, and the rules of reading progress."""

from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tankobox.domain.browsing import (
    Order,
    Progress,
    ProgressRecord,
    Read,
    Sort,
    Status,
    Taken,
    next_progress,
    reading_key,
    shown_progress,
    sort_order,
    status_of,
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


def take(
    stored: ProgressRecord | None,
    page: int,
    finished: bool | None = None,
    page_count: int | None = 10,
    reader: str | None = None,
    sequence: int | None = None,
    *,
    reading: str | None = None,
    past: bool = False,
    mark: bool = False,
    counted: bool = False,
    age: timedelta | None = None,
    after: int = 0,
) -> Taken | None:
    return next_progress(
        stored,
        page_count,
        page=page,
        finished=finished,
        reader=reader,
        sequence=sequence,
        reading=reading,
        past=past,
        mark=mark,
        counted=counted,
        age=age,
        after=after,
        now=NOW,
    )


def report(
    stored: ProgressRecord | None,
    page: int,
    finished: bool | None = None,
    page_count: int | None = 10,
    reader: str | None = None,
    sequence: int | None = None,
) -> ProgressRecord | None:
    taken = take(stored, page, finished, page_count, reader, sequence)
    return None if taken is None else taken.record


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


def test_the_last_page_finishes_a_comic() -> None:
    assert report(None, 9) == ProgressRecord(9, True, NOW, None, None, NOW)
    assert report(None, 40) == ProgressRecord(9, True, NOW, None, None, NOW)
    assert report(None, 8) == ProgressRecord(8, False, NOW, None, None, NOW)
    # A report that does not say which reading it is of never undoes that.
    back = report(record(finished=True), 0)
    assert back is not None and back.finished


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
    shown = Progress(page, False, BEFORE, None, Status.IN_PROGRESS)
    assert shown_progress(record(page=7), page_count) == shown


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


READ_AT_ONCE = ProgressRecord(9, True, BEFORE, "tab", 5, BEFORE)


def test_a_new_reading_of_a_finished_comic_is_in_progress() -> None:
    taken = take(READ_AT_ONCE, 1, reading="second")

    assert taken == Taken(ProgressRecord(1, False, NOW, "tab", 5, NOW, True), None)
    assert status_of(taken.record) is Status.IN_PROGRESS
    # Still so back on the first page, which a comic never finished is unread on.
    first = take(taken.record, 0, reading="second")
    assert first is not None and status_of(first.record) is Status.IN_PROGRESS
    assert first.record.status_changed_at == NOW
    end = take(first.record, 9, reading="second")
    assert end is not None and end.read == Read(NOW, "second")
    assert (end.record.finished, end.record.again) == (True, False)


def test_looking_back_in_the_reading_that_finished_it_keeps_it_read() -> None:
    taken = take(READ_AT_ONCE, 7, reading="first", counted=True)

    assert taken is not None and taken.read is None
    assert (taken.record.last_page, taken.record.finished) == (7, True)
    assert taken.record.status_changed_at == BEFORE


@pytest.mark.parametrize("counted", [True, False])
def test_reaching_the_end_counts_each_reading_once(counted: bool) -> None:
    for stored in [None, record(), READ_AT_ONCE]:
        taken = take(stored, 9, reading="mine", counted=counted)
        if counted and stored is not None and not stored.finished:
            # Said again after something else has made it unfinished: it is old news.
            assert taken is None
            continue
        assert taken is not None and taken.record.finished
        assert taken.read == (None if counted else Read(NOW, "mine"))


def test_a_counted_reading_ending_again_after_it_was_undone_is_finished_without_a_read() -> None:
    # Marked unread elsewhere, and then the same reader, further on, reaches the end once more.
    unread = ProgressRecord(0, False, BEFORE, "tab", 5, BEFORE)

    taken = take(unread, 9, True, reader="tab", sequence=8, reading="mine", counted=True)

    assert taken is not None and taken.read is None
    assert taken.record == ProgressRecord(9, True, NOW, "tab", 8, NOW)


def test_an_end_reached_after_a_mark_that_names_no_reader_finishes_again() -> None:
    # Marked unread elsewhere, and then the reader still open goes to the end once more. The age
    # of its place says that it is newer than the mark, which the record's name no longer can.
    unread = ProgressRecord(0, False, BEFORE, None, None, BEFORE)

    taken = take(unread, 9, True, reader="tab", sequence=8, reading="r", counted=True, age=NEW)

    assert taken is not None and taken.read is None and taken.record.finished


@pytest.mark.parametrize(("reader", "sequence"), [("other", 8), (None, None), ("tab", None)])
def test_an_end_that_may_be_an_old_repeat_undoes_nothing(
    reader: str | None, sequence: int | None
) -> None:
    # Another tab has been heard since, or the report says nothing of its order.
    newer = ProgressRecord(0, False, BEFORE, "tab", 5, BEFORE)

    assert take(newer, 9, True, reader=reader, sequence=sequence, reading="r", counted=True) is None


def test_a_comic_that_is_read_is_not_counted_again_by_a_mark_or_a_report_of_no_reading() -> None:
    for taken in [
        take(READ_AT_ONCE, 9, True, mark=True),
        take(READ_AT_ONCE, 9, True, reading="other", mark=True),
        take(READ_AT_ONCE, 9),
    ]:
        assert taken is not None and taken.read is None


def test_marking_as_read_counts_one_read() -> None:
    marked = take(record(), 9, True, mark=True)
    assert marked is not None and marked.read == Read(NOW, None)
    # Under the reading whose unsaved end it takes the place of, so that the end is not
    # counted again if it arrives after all.
    stead = take(record(), 9, True, reading="mine", mark=True)
    assert stead is not None and stead.read == Read(NOW, "mine")
    # Read before, unread since, and marked again in the name of the same reading.
    again = take(record(), 9, True, reading="mine", mark=True, counted=True)
    assert again is not None and again.read == Read(NOW, None)


def test_marking_as_unread_leaves_the_history_and_is_unread() -> None:
    taken = take(replace(record(), again=True), 0, False, mark=True)

    assert taken is not None and taken.read is None
    assert status_of(taken.record) is Status.UNREAD


@pytest.mark.parametrize("how", ["late", "past"])
def test_an_end_that_comes_after_its_time_is_kept_in_the_history_only(how: str) -> None:
    stored = ProgressRecord(3, False, BEFORE, "tab", 5, BEFORE)

    taken = take(
        stored,
        9,
        True,
        reader="tab",
        sequence=4 if how == "late" else 6,
        reading="old",
        past=how == "past",
    )

    assert taken is not None and taken.read == Read(NOW, "old")
    # Where the person is now is left alone; it is being read again.
    assert taken.record == replace(stored, again=True)


@pytest.mark.parametrize("how", ["late", "past"])
def test_anything_else_that_comes_after_its_time_changes_nothing(how: str) -> None:
    past, sequence = how == "past", 4 if how == "late" else 6
    sent = {"reader": "tab", "sequence": sequence, "past": past}
    assert take(record(), 3, reading="old", **sent) is None
    assert take(record(), 9, True, reading="old", counted=True, **sent) is None
    assert take(record(), 0, False, mark=True, **sent) is None


def test_an_end_owed_for_a_comic_with_nothing_stored_is_simply_saved() -> None:
    taken = take(None, 9, True, reading="old", past=True)

    assert taken is not None and taken.record.finished and taken.read == Read(NOW, "old")


def test_an_older_reader_is_one_reading_by_its_name() -> None:
    assert reading_key("mine", "tab", mark=False) == "mine"
    assert reading_key(None, "tab", mark=False) == "tab"
    assert reading_key(None, "tab", mark=True) is None
    assert reading_key("mine", None, mark=True) == "mine"


# Longer ago than BEFORE, when the records here were written, and not as long.
OLD = NOW - BEFORE + timedelta(seconds=1)
NEW = NOW - BEFORE - timedelta(seconds=1)


@pytest.mark.parametrize("reader", ["mine", None])
def test_a_place_older_than_another_readers_record_moves_nothing(reader: str | None) -> None:
    theirs = ProgressRecord(3, False, BEFORE, "tab", 5, BEFORE)

    assert take(theirs, 2, reader=reader, sequence=9, reading="r", age=OLD) is None


def test_an_old_end_overtaken_by_another_reader_is_kept_in_the_history_only() -> None:
    theirs = ProgressRecord(3, False, BEFORE, "tab", 5, BEFORE)

    taken = take(theirs, 9, True, reader="mine", sequence=9, reading="r", age=OLD)

    assert taken is not None and taken.read is not None and taken.read.reading == "r"
    assert taken.record == replace(theirs, again=True)


@pytest.mark.parametrize(
    ("stored", "sent"),
    [
        # Made after the record was written.
        (record(), {"reader": "mine", "age": NEW}),
        # Our own report, which had not been answered when the place was made.
        (record(), {"reader": "tab", "age": OLD, "after": 4}),
        # A record that no reader wrote says nothing of another reading.
    ],
)
def test_an_old_place_is_stored_where_nothing_newer_is_known(
    stored: ProgressRecord, sent: dict[str, Any]
) -> None:
    taken = take(stored, 3, sequence=9, **sent)

    assert taken is not None and taken.record.last_page == 3


def test_a_record_dated_after_now_is_not_newer_than_anything() -> None:
    # The server's clock has gone back since it was written.
    later = ProgressRecord(3, False, NOW + timedelta(hours=1), "tab", 5, BEFORE)

    taken = take(later, 2, reader="mine", sequence=9, reading="r", age=OLD)

    assert taken is not None and taken.record.last_page == 2


@pytest.mark.parametrize("kept", [record(), record(reader=None, sequence=None)])
def test_a_mark_that_names_no_reader_leaves_the_record_to_none(kept: ProgressRecord) -> None:
    marked = take(kept, 0, False, reader=None, sequence=None, mark=True)

    assert marked is not None
    assert (marked.record.reader, marked.record.sequence) == (None, None)
    # So a place older than the mark gives way to it, whatever was heard from us before: here a
    # report after ``after``, whose answer was lost.
    assert take(marked.record, 3, reader="tab", sequence=8, age=OLD, after=4) is None


def test_an_end_owed_that_makes_the_first_record_leaves_it_under_its_readers_name() -> None:
    owed = take(None, 9, True, reader="tab", sequence=None, reading="old", past=True)

    assert owed is not None and (owed.record.reader, owed.record.sequence) == ("tab", None)
    # Ours, though it has no count, so the newer place that made the end owed is stored.
    taken = take(owed.record, 3, reader="tab", sequence=1, reading="new", age=OLD)
    assert taken is not None and taken.record.last_page == 3
    # And anyone else's older place is not.
    assert take(owed.record, 3, reader="other", sequence=1, reading="r", age=OLD) is None


def test_a_place_is_dated_when_it_was_reached_not_when_it_arrived() -> None:
    hour = timedelta(hours=1)

    taken = take(None, 9, True, reader="tab", sequence=1, reading="r", age=hour)

    assert taken is not None and taken.read == Read(NOW - hour, "r")
    assert (taken.record.last_read_at, taken.record.status_changed_at) == (NOW - hour, NOW - hour)


def test_a_late_retry_does_not_beat_a_place_reached_after_it() -> None:
    # One reader turns and fails to save, another turns two seconds later, and the retry of the
    # first arrives before the second's save.
    first = take(record(), 3, reader="one", sequence=1, age=timedelta(seconds=5))
    assert first is not None

    second = take(first.record, 7, reader="two", sequence=1, age=timedelta(seconds=3))

    assert second is not None and second.record.last_page == 7


def test_a_record_is_never_dated_back_past_what_it_held() -> None:
    at = NOW - timedelta(seconds=1)
    # Ours, unanswered, and stored after the place now sent was reached.
    held = ProgressRecord(2, False, at, "tab", 5, BEFORE)

    taken = take(held, 3, reader="tab", sequence=6, age=timedelta(seconds=5), after=4)

    assert taken is not None and taken.record.last_read_at == at


def test_a_record_dated_after_now_does_not_hold_the_date_up() -> None:
    later = ProgressRecord(2, False, NOW + timedelta(hours=1), "tab", 5, BEFORE)

    taken = take(later, 3, reader="tab", sequence=6, age=timedelta(seconds=5))

    assert taken is not None and taken.record.last_read_at == NOW - timedelta(seconds=5)


def test_a_browser_clock_gone_wrong_dates_a_place_a_month_back_at_most() -> None:
    taken = take(None, 3, reader="tab", sequence=1, age=timedelta(days=3650))

    assert taken is not None and taken.record.last_read_at == NOW - timedelta(days=30)


def test_an_end_the_history_alone_takes_is_dated_when_it_was_reached() -> None:
    hour = timedelta(hours=1)
    theirs = ProgressRecord(3, False, NOW - timedelta(minutes=1), "tab", 5, BEFORE)

    taken = take(theirs, 9, True, reader="mine", sequence=9, reading="r", age=hour)

    assert taken is not None and taken.read == Read(NOW - hour, "r")


@dataclass
class Shelf:
    """One comic, as the server keeps it."""

    record: ProgressRecord | None = None
    reads: list[str | None] = field(default_factory=list)

    def take(self, sent: Sent) -> None:
        taken = take(
            self.record,
            sent.page,
            sent.finished,
            5,
            sent.tab,
            sent.sequence,
            reading=sent.reading,
            past=sent.past,
            counted=sent.reading in self.reads,
        )
        if taken is None:
            return
        self.record = taken.record
        if taken.read is not None:
            self.reads.append(taken.read.reading)
        assert len(set(self.reads)) == len(self.reads)
        if status_of(self.record) is Status.READ:
            assert self.reads


@dataclass(frozen=True)
class Sent:
    tab: str
    sequence: int
    reading: str
    page: int
    finished: bool | None
    past: bool


@st.composite
def readings(draw: st.DrawFn) -> list[Sent]:
    """What a few readings, in a tab or two, send, in the order they are sent."""
    sent: list[Sent] = []
    counts = {"a": 0, "b": 0}
    for number in range(draw(st.integers(1, 4))):
        tab = draw(st.sampled_from(sorted(counts)))
        for page in draw(st.lists(st.integers(0, 4), min_size=1, max_size=5)):
            counts[tab] += 1
            # The reader says it is finished at the last page, and may go on saying so.
            done = True if page == 4 else None
            past = page == 4 and draw(st.booleans())
            sent.append(Sent(tab, counts[tab], f"r{number}", page, done, past))
    return sent


def ended(sent: list[Sent]) -> set[str]:
    return {one.reading for one in sent if one.page == 4}


@given(readings(), st.data())
def test_any_order_and_repeats_of_saves_give_one_read_for_each_reading_that_ended(
    sent: list[Sent], data: st.DataObject
) -> None:
    again = data.draw(st.lists(st.sampled_from(sent), max_size=6))
    shelf = Shelf()

    for one in data.draw(st.permutations(sent + again)):
        shelf.take(one)

    assert sorted(shelf.reads) == sorted(ended(sent))  # type: ignore[type-var]


@given(readings())
def test_saves_that_arrive_in_order_leave_the_status_of_the_newest_reading(
    sent: list[Sent],
) -> None:
    sent = [replace(one, past=False) for one in sent]
    shelf = Shelf()

    for one in sent:
        shelf.take(one)

    assert shelf.record is not None
    newest = sent[-1].reading
    if newest in ended(sent):
        assert status_of(shelf.record) is Status.READ
    elif sent[-1].page > 0 or ended(sent):
        assert status_of(shelf.record) is Status.IN_PROGRESS
    else:
        assert status_of(shelf.record) is not Status.READ


@pytest.mark.parametrize(("changed", "dated"), [(1, 1), (5, 3)])
def test_an_old_end_does_not_date_the_status_by_its_arrival(changed: int, dated: int) -> None:
    hour = timedelta(hours=1)
    stored = ProgressRecord(9, True, NOW - hour, "other", 1, NOW - changed * hour)

    taken = take(stored, 9, reader="tab", sequence=1, reading="mine", age=3 * hour)

    assert taken is not None and taken.read == Read(NOW - 3 * hour, "mine")
    assert taken.record.status_changed_at == NOW - dated * hour
