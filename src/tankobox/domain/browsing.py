"""How comics can be listed, and the rules of reading progress."""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from enum import StrEnum


class Status(StrEnum):
    """What comics can be listed by: how far they have been read, or what became of the file.

    A comic is ``read`` once finished, ``in_progress`` if a later page than the first has been
    reached or it is being read again, and otherwise ``unread``. ``missing`` and ``unreadable``
    are about the file, and such a comic is also one of the three.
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
class SortBy:
    """One of the sorts a list is in, and which way round."""

    sort: Sort
    order: Order


def sorting(sorts: Sequence[Sort], orders: Sequence[Order]) -> list[SortBy]:
    """The sorts asked for, the main one first, or else by series. The n-th order goes with
    the n-th sort, and a sort without one goes its usual way."""
    return [
        SortBy(sort, sort_order(sort, orders[place] if place < len(orders) else None))
        for place, sort in enumerate(sorts or [Sort.SERIES])
    ]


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
    status: Status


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
    # Finished before, and being read once more, which even its first page then counts as.
    again: bool = False


@dataclass(frozen=True)
class Read:
    """One time a comic was finished, as it is kept in its history."""

    read_at: datetime
    # The reading that reached the end, so that it is counted only once. None for a mark.
    reading: str | None


@dataclass(frozen=True)
class Taken:
    """What a report leaves to be stored: the progress, and a read to add to the history."""

    record: ProgressRecord
    read: Read | None


# How far back a browser's word on the age of a place may date it. A retry waits as long as its
# tab stays open, which through sleep can be days. A clock changed meanwhile misdates by no more.
LONGEST_AGO = timedelta(days=30)


def status_of(record: ProgressRecord | None) -> Status:
    """How far a comic has been read. Nothing stored is unread."""
    if record is None:
        return Status.UNREAD
    if record.finished:
        return Status.READ
    if record.last_page > 0 or record.again:
        return Status.IN_PROGRESS
    return Status.UNREAD


def reading_key(reading: str | None, reader: str | None, *, mark: bool) -> str | None:
    """What a reading is told apart by. A web app from before readings were named sends only
    its reader's name, which then has to do."""
    return reading if reading is not None or mark else reader


def shown_progress(record: ProgressRecord, page_count: int | None) -> Progress:
    # The file may have been replaced by a shorter one. The stored page is kept, in case it
    # comes back.
    page = record.last_page if not page_count else min(record.last_page, page_count - 1)
    return Progress(
        page, record.finished, record.last_read_at, record.status_changed_at, status_of(record)
    )


def next_progress(
    stored: ProgressRecord | None,
    page_count: int | None,
    *,
    page: int,
    finished: bool | None,
    reader: str | None,
    sequence: int | None,
    reading: str | None,
    past: bool,
    mark: bool,
    counted: bool,
    age: timedelta | None,
    after: int,
    now: datetime,
) -> Taken | None:
    """What a report of the page a comic is at, counted from 0, leaves stored.

    A report says that the comic is finished (``finished``, or else the last page) or that a page
    has been turned to. ``reading`` names one stretch of reading, from opening the reader to
    closing it, and ``counted`` says that the history has a read of it already. A ``mark`` is a
    person saying read or unread, not a page turned.

    - Each reading that reaches the end adds one read, and a mark as read adds one unless the
      comic is read already.
    - Turning a page of a finished comic in a new reading puts it in progress again. In the
      reading that finished it, or one that isn't named, it stays read.

    A report is late if the same ``reader`` has been heard with a ``sequence`` no lower. It is
    overtaken if its place was reached ``age`` ago, and since then another reading has been
    stored: any that is not under this reader's name, or is but for a count no higher than
    ``after``, that of its last report answered when the place was reached. A mark naming no
    reader takes the record's name away; a record with a name and no count was made by that
    reader's ``past`` report. A time after ``now``, from a clock since set back, says nothing of
    what is newer.

    A late report, an overtaken one and a ``past`` one, of a place the reader has since left, move
    nothing: the most they do is add the read they tell of. None if there is nothing to store.

    What is stored and read is dated when its place was reached, so that a retry which arrives
    late does not pass for newer than a place reached after it: ``age`` ago, ``LONGEST_AGO`` at
    most, and a record's date never goes back.
    """
    late = (
        stored is not None
        and reader is not None
        and reader == stored.reader
        and sequence is not None
        and stored.sequence is not None
        and sequence <= stored.sequence
    )
    overtaken = (
        stored is not None
        and age is not None
        and now - age < stored.last_read_at <= now
        and not (
            reader is not None
            and reader == stored.reader
            and (stored.sequence is None or stored.sequence > after)
        )
    )
    last = False
    # A count that is not known must not move the page.
    if page_count:
        page = min(page, page_count - 1)
        last = page == page_count - 1
    ends = finished is True or (finished is None and last)
    key = reading_key(reading, reader, mark=mark)
    reached = now if age is None else now - min(age, LONGEST_AGO)
    read = Read(reached, None if counted else key)

    if stored is not None and (late or past or overtaken):
        if mark or not ends or counted or key is None:
            return None
        # It was finished, and since then the person has gone on.
        again = stored.again or status_of(stored) is Status.IN_PROGRESS
        changed = _not_before(reached, stored.status_changed_at, now)
        return _timed(stored, replace(stored, again=again), changed, read)

    added = None
    again = False
    if finished is False:
        finished = False
    elif ends:
        if stored is not None and not stored.finished and counted and not mark:
            # This reading was counted, and something has undone that since. A report that was
            # not overtaken, or a later one from the reader heard from last, is known to have
            # reached the end since; any other may be an old report said again.
            newer = age is not None or (
                reader is not None
                and reader == stored.reader
                and sequence is not None
                and stored.sequence is not None
            )
            if not newer:
                return None
        if stored is None or not stored.finished:
            added = read if mark or not counted else None
        elif reading is not None and not mark and not counted:
            # Another reading, gone straight to the end of a comic that is read.
            added = read
        finished = True
    elif stored is not None and stored.finished and (reading is None or counted):
        finished = True
    else:
        finished = False
        again = stored is not None and (stored.again or stored.finished)
    # A report that says nothing of its order leaves the last one's to be compared with.
    if mark and reader is None:
        sequence = None  # said elsewhere, so the record is no reader's now
    elif reader is None or sequence is None:
        reader, sequence = (reader, None) if stored is None else (stored.reader, stored.sequence)
    if stored is not None:
        reached = _not_before(reached, stored.last_read_at, now)
    new = ProgressRecord(page, finished, reached, reader, sequence, None, again)
    changed = _not_before(reached, None if stored is None else stored.status_changed_at, now)
    return _timed(stored, new, changed, added)


def _not_before(at: datetime, held: datetime | None, now: datetime) -> datetime:
    """``at``, or the date ``held`` if that is later, as a date never goes back. One after ``now``,
    from a clock since set back, holds nothing."""
    return held if held is not None and at < held <= now else at


def _timed(
    stored: ProgressRecord | None, new: ProgressRecord, now: datetime, read: Read | None
) -> Taken:
    """With the time its status changed, which being finished once more also is."""
    changed = None if stored is None else stored.status_changed_at
    finished_again = read is not None and stored is not None and stored.finished and new.finished
    if status_of(new) is not status_of(stored) or finished_again:
        changed = now
    return Taken(replace(new, status_changed_at=changed), read)
