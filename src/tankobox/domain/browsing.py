"""How comics can be listed, and the rules of reading progress."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum


class Status(StrEnum):
    """What comics can be listed by: how far they have been read, or what became of the file.

    A comic is ``read`` once finished, ``in_progress`` if a later page than the first has been
    reached, and otherwise ``unread``. ``missing`` and ``unreadable`` are about the file, and
    such a comic is also one of the three.
    """

    UNREAD = "unread"
    IN_PROGRESS = "in_progress"
    READ = "read"
    MISSING = "missing"
    UNREADABLE = "unreadable"


class Sort(StrEnum):
    SERIES = "series"
    TITLE = "title"
    ADDED = "added"
    LAST_READ = "last_read"
    STATUS_CHANGED = "status_changed"


class Order(StrEnum):
    ASC = "asc"
    DESC = "desc"


def sort_order(sort: Sort, order: Order | None) -> Order:
    """The order asked for, or else newest first for times and ascending for names."""
    if order is not None:
        return order
    times = (Sort.ADDED, Sort.LAST_READ, Sort.STATUS_CHANGED)
    return Order.DESC if sort in times else Order.ASC


@dataclass(frozen=True)
class Filters:
    library: int | None = None
    q: str | None = None
    # A series as the series list gives it; "" for comics that have none.
    series: str | None = None
    status: Status | None = None


@dataclass(frozen=True)
class Progress:
    """Where a comic is at, as a reader is told."""

    page: int
    finished: bool
    last_read_at: datetime
    status_changed_at: datetime | None


@dataclass(frozen=True)
class ProgressRecord:
    """What is kept of a comic's progress."""

    last_page: int
    finished: bool
    last_read_at: datetime
    # Which reader last reported, and its count of reports, so that a late one can be told.
    reader: str | None
    sequence: int | None
    # When it last went between unread, in progress and read, which ``last_read_at``, moved by
    # every report, does not say. None if it never has.
    status_changed_at: datetime | None = None


def status_of(finished: bool, last_page: int) -> Status:
    """How far a comic has been read."""
    if finished:
        return Status.READ
    return Status.IN_PROGRESS if last_page > 0 else Status.UNREAD


# A retry waits as long as its tab stays open, which through sleep can be days. A browser with a
# changed clock misdates a place by no more than this.
LONGEST_AGO = timedelta(days=30)


def shown_progress(record: ProgressRecord, page_count: int | None) -> Progress:
    # The file may have been replaced by a shorter one. The stored page is kept, in case it
    # comes back.
    page = record.last_page if not page_count else min(record.last_page, page_count - 1)
    return Progress(page, record.finished, record.last_read_at, record.status_changed_at)


def next_progress(
    stored: ProgressRecord | None,
    page_count: int | None,
    *,
    page: int,
    finished: bool | None,
    reader: str | None,
    sequence: int | None,
    age: timedelta | None,
    after: int,
    now: datetime,
) -> ProgressRecord | None:
    """What a report of the page a comic is at, counted from 0, leaves stored.

    None if it arrived late: from the same ``reader`` with a ``sequence`` no higher than the last
    one's. None too if it was overtaken: its place was reached ``age`` ago, and since then a
    report has been stored that is not under this reader's name, or is but for a count no higher
    than ``after``, that of its last report answered when the place was reached. A time after
    ``now``, from a clock since set back, says nothing of what is newer.

    A record is dated when its place was reached, so that a retry which arrives late does not pass
    for newer than a place reached after it: ``age`` ago, ``LONGEST_AGO`` at most, and a record's
    date never goes back.

    Reaching the last page finishes the comic, and it stays finished; ``finished`` overrides both.
    """
    if (
        stored is not None
        and reader is not None
        and reader == stored.reader
        and sequence is not None
        and stored.sequence is not None
        and sequence <= stored.sequence
    ):
        return None
    if (
        stored is not None
        and age is not None
        and now - age < stored.last_read_at <= now
        and not (
            reader is not None
            and reader == stored.reader
            and stored.sequence is not None
            and stored.sequence > after
        )
    ):
        return None
    last = False
    # A count that is not known must not move the page.
    if page_count:
        page = min(page, page_count - 1)
        last = page == page_count - 1
    # A person saying read or unread, not a page turned.
    marked = finished is not None
    if finished is None:
        finished = (stored is not None and stored.finished) or last
    # A report that says nothing of its order leaves the last one's to be compared with.
    if reader is None and marked:
        sequence = None  # said elsewhere, so the record is no reader's now
    elif reader is None or sequence is None:
        reader, sequence = (None, None) if stored is None else (stored.reader, stored.sequence)
    reached = now if age is None else now - min(age, LONGEST_AGO)
    if stored is not None and reached < stored.last_read_at <= now:
        reached = stored.last_read_at
    # A comic with nothing stored is unread.
    before, changed_at = Status.UNREAD, None
    if stored is not None:
        before = status_of(stored.finished, stored.last_page)
        changed_at = stored.status_changed_at
    if status_of(finished, page) is not before:
        changed_at = reached
    return ProgressRecord(page, finished, reached, reader, sequence, changed_at)
