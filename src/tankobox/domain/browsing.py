"""How comics can be listed, and the rules of reading progress."""

from dataclasses import dataclass
from datetime import datetime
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


class Order(StrEnum):
    ASC = "asc"
    DESC = "desc"


def sort_order(sort: Sort, order: Order | None) -> Order:
    """The order asked for, or else newest first for times and ascending for names."""
    if order is not None:
        return order
    return Order.DESC if sort in (Sort.ADDED, Sort.LAST_READ) else Order.ASC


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


@dataclass(frozen=True)
class ProgressRecord:
    """What is kept of a comic's progress."""

    last_page: int
    finished: bool
    last_read_at: datetime
    # Which reader last reported, and its count of reports, so that a late one can be told.
    reader: str | None
    sequence: int | None


def shown_progress(record: ProgressRecord, page_count: int | None) -> Progress:
    # The file may have been replaced by a shorter one. The stored page is kept, in case it
    # comes back.
    page = record.last_page if not page_count else min(record.last_page, page_count - 1)
    return Progress(page, record.finished, record.last_read_at)


def next_progress(
    stored: ProgressRecord | None,
    page_count: int | None,
    *,
    page: int,
    finished: bool | None,
    reader: str | None,
    sequence: int | None,
    now: datetime,
) -> ProgressRecord | None:
    """What a report of the page a comic is at, counted from 0, leaves stored.

    None if it arrived late: from the same ``reader`` with a ``sequence`` no higher than the last
    one's. Reaching the last page finishes the comic, and it stays finished; ``finished``
    overrides both.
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
    last = False
    # A count that is not known must not move the page.
    if page_count:
        page = min(page, page_count - 1)
        last = page == page_count - 1
    if finished is None:
        finished = (stored is not None and stored.finished) or last
    # A report that says nothing of its order leaves the last one's to be compared with.
    if reader is None or sequence is None:
        reader, sequence = (None, None) if stored is None else (stored.reader, stored.sequence)
    return ProgressRecord(page, finished, now, reader, sequence)
