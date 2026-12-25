"""The order comics are listed in, by one sort or several, against a plain Python sort."""

import random
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any

import pytest
from sqlalchemy import Engine, event

from tankobox.domain.browsing import Filters, Order, Sort, SortBy
from tankobox.domain.comic import ComicFormat, LibraryType
from tankobox.infrastructure.db import session_factory, upgrade, write_transaction
from tankobox.infrastructure.tables import Comic, Library, ReadingProgress
from tankobox.infrastructure.unit_of_work import SqliteUnitOfWork

COMICS = 120
TRIALS = 300


@dataclass(frozen=True)
class Kept:
    """What of a comic its order depends on."""

    id: int
    series: str | None
    volume: float | None
    number: float | None
    title: str
    added: datetime
    last_read: datetime | None
    status_changed: datetime | None


# A value to compare by, and whether comics that have none come last whichever way round.
Key = tuple[Callable[[Kept], Any], bool, bool]


def _keys(sorts: Sequence[SortBy], utc_offset: int) -> list[Key]:
    """What to compare by, the weightiest first: each value, descending, and empty ones last."""

    def day(of: datetime | None) -> date | None:
        return None if of is None else (of + timedelta(minutes=utc_offset)).date()

    keys: list[Key] = []
    for place, by in enumerate(sorts):
        down = by.order is Order.DESC
        last = place == len(sorts) - 1
        match by.sort:
            case Sort.SERIES:
                keys.append((lambda c: c.series, down, True))
                if last:
                    keys += [
                        (lambda c: c.volume, down, False),
                        (lambda c: c.number, down, False),
                        (lambda c: c.title, down, False),
                        (lambda c: c.id, down, False),
                    ]
            case Sort.TITLE:
                keys.append((lambda c: c.title, down, False))
                if len(sorts) == 1:
                    keys.append((lambda c: c.id, down, False))
            case time:
                name = time.value
                if last:
                    keys.append((lambda c, n=name: getattr(c, n), down, True))
                else:
                    keys.append((lambda c, n=name: day(getattr(c, n)), down, True))
    used = {by.sort for by in sorts}
    if len(sorts) == 1:
        # As a single sort has always been.
        if sorts[0].sort not in (Sort.SERIES, Sort.TITLE):
            keys += [(lambda c: c.title, False, False), (lambda c: c.id, False, False)]
        return keys
    if sorts[-1].sort is not Sort.SERIES:
        if Sort.SERIES not in used:
            keys.append((lambda c: c.series, False, True))
        keys += [(lambda c: c.volume, False, False), (lambda c: c.number, False, False)]
        if Sort.TITLE not in used:
            keys.append((lambda c: c.title, False, False))
    keys.append((lambda c: c.id, False, False))
    return keys


def _expected(comics: list[Kept], sorts: Sequence[SortBy], utc_offset: int) -> list[int]:
    ordered = list(comics)
    # A stable sort by each key, the least first. As SQLite has it, no value is the smallest.
    for value, down, empty_last in reversed(_keys(sorts, utc_offset)):
        ordered.sort(key=lambda c: (False,) if value(c) is None else (True, value(c)), reverse=down)
        if empty_last:
            ordered.sort(key=lambda c: value(c) is None)
    return [c.id for c in ordered]


def _comics(chosen: random.Random) -> list[Kept]:
    midnight = datetime(2026, 3, 1, tzinfo=UTC)

    def when() -> datetime:
        # Three days, and often close to a midnight, so that days tie and time zones matter.
        return midnight + timedelta(
            days=chosen.randrange(3), minutes=chosen.choice([-90, -30, 0, 30, 90, 600])
        )

    comics = []
    for comic_id in range(1, COMICS + 1):
        read = chosen.random() < 0.5
        comics.append(
            Kept(
                comic_id,
                chosen.choice([None, "alpha", "beta", "gamma"]),
                chosen.choice([None, 1.0, 2.0]),
                chosen.choice([None, 1.0, 1.5, 10.0]),
                chosen.choice(["", "one", "two", "zed"]),
                when(),
                when() if read else None,
                when() if read and chosen.random() < 0.7 else None,
            )
        )
    return comics


def _store(engine: Engine, comics: list[Kept]) -> SqliteUnitOfWork:
    upgrade(engine)
    with write_transaction(session_factory(engine)) as session:
        session.add(Library(id=1, name="L", type=LibraryType.COMICS, root_path=""))
        session.flush()
        for comic in comics:
            session.add(
                Comic(
                    id=comic.id,
                    library_id=1,
                    relative_path=f"{comic.id}.cbz",
                    disk_path=f"{comic.id}.cbz",
                    format=ComicFormat.CBZ,
                    size=1,
                    mtime_ns=1,
                    added_at=comic.added,
                    series_sort=comic.series,
                    volume_sort=comic.volume,
                    number_sort=comic.number,
                    title_sort=comic.title,
                )
            )
            session.flush()
            if comic.last_read is not None:
                session.add(
                    ReadingProgress(
                        comic_id=comic.id,
                        last_read_at=comic.last_read,
                        status_changed_at=comic.status_changed,
                    )
                )
    return SqliteUnitOfWork(session_factory(engine))


def test_any_sorts_give_the_order_a_plain_sort_does(engine: Engine) -> None:
    chosen = random.Random(1)
    comics = _comics(chosen)
    uow = _store(engine, comics)

    with uow.read() as repos:
        for trial in range(TRIALS):
            sorts = [
                SortBy(sort, chosen.choice(list(Order)))
                for sort in chosen.sample(list(Sort), chosen.randint(1, len(Sort)))
            ]
            utc_offset = chosen.choice([-840, -60, 0, 60, 330, 840])
            offset = chosen.choice([0, 0, 7, 50])

            listed = repos.catalog.matching(Filters(), sorts, offset, 200, (), utc_offset)

            assert [c.id for c in listed] == _expected(comics, sorts, utc_offset)[offset:], (
                f"trial {trial}: {sorts} at {utc_offset}"
            )


@pytest.mark.parametrize(
    "sorts",
    [[sort] for sort in Sort]
    + [[Sort.SERIES, Sort.TITLE], [Sort.ADDED, Sort.SERIES], [Sort.LAST_READ, Sort.ADDED]],
)
@pytest.mark.parametrize("order", list(Order))
def test_every_order_ends_with_the_id(engine: Engine, sorts: list[Sort], order: Order) -> None:
    # SQLite happens to give ties by id, so paging alone would not show that this is missing.
    uow = _store(engine, [])
    asked: list[str] = []
    event.listen(engine, "before_cursor_execute", lambda *call: asked.append(call[2]))

    with uow.read() as repos:
        repos.catalog.matching(Filters(), [SortBy(sort, order) for sort in sorts], 0, 1, ())

    ordered = next(sql for sql in asked if "ORDER BY" in sql).split("ORDER BY")[1]
    assert re.search(r"comic\.id (ASC|DESC)\s+LIMIT", ordered), ordered
