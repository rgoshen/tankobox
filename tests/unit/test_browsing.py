"""How comics are listed, and the rules of reading progress."""

from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta

import pytest
from hypothesis import given
from hypothesis import strategies as st

from tankobox.domain.browsing import (
    LONGEST_AGO,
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
    age: timedelta | None = None,
    after: int = 0,
) -> ProgressRecord | None:
    taken = take(stored, page, finished, page_count, reader, sequence, age=age, after=after)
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
    taken = take(record(), 0, False, mark=True)

    assert taken is not None and (taken.record.reader, taken.record.sequence) == (None, None)


def test_a_status_is_dated_when_its_place_was_reached() -> None:
    taken = report(None, 3, age=HOUR)

    assert taken is not None and taken.status_changed_at == NOW - HOUR
