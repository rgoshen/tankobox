"""Browsing, search, progress and removal, over comics a real scan found."""
# ruff: noqa: RUF001

import sqlite3
import threading
import unicodedata
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event, select, text

from factories import make_cbz
from tankobox.application import scanning
from tankobox.application.jobs import Job, JobContext, JobQueue, Lane
from tankobox.config import Settings
from tankobox.domain.comic import FileStatus, LibraryType
from tankobox.infrastructure import archives
from tankobox.infrastructure.comicinfo import parse_comicinfo
from tankobox.infrastructure.db import session_factory, upgrade, write_transaction
from tankobox.infrastructure.image_drawing import CoverFiles, PillowDrawing
from tankobox.infrastructure.jxl import Jxl
from tankobox.infrastructure.storage import storage_for
from tankobox.infrastructure.tables import Comic, Library, ReadingProgress
from tankobox.infrastructure.unit_of_work import SqliteUnitOfWork
from tankobox.web.app import create_app


class Catalog:
    """A signed-in client, and libraries that a real scan fills."""

    def __init__(self, engine: Engine, tmp_path: Path, client: TestClient, app: FastAPI) -> None:
        self.engine = engine
        self.client = client
        self.app = app
        self.sessions = session_factory(engine)
        self.queue = JobQueue(SqliteUnitOfWork(self.sessions))
        self.settings = Settings(
            config_dir=tmp_path / "config", libraries_dir=tmp_path / "libraries"
        )
        self.libraries: dict[str, int] = {}
        self.files = 0

    def folder(self, kind: str = "comics") -> Path:
        return self.settings.libraries_dir / kind

    def library(self, kind: str = "comics") -> int:
        if kind not in self.libraries:
            self.folder(kind).mkdir(parents=True, exist_ok=True)
            with self.sessions.begin() as session:
                row = Library(name=kind, type=LibraryType(kind), root_path=kind)
                session.add(row)
                session.flush()
                self.libraries[kind] = row.id
        return self.libraries[kind]

    def add(self, name: str, kind: str = "comics", pages: int = 3, **fields: str) -> None:
        """A comic file with these ``ComicInfo.xml`` fields. It is found by the next scan."""
        self.library(kind)
        info = "".join(f"<{k}>{escape(v)}</{k}>" for k, v in fields.items())
        # A different page size for each, so that no two have the same fingerprint.
        self.files += 1
        make_cbz(
            self.folder(kind) / name,
            pages=pages,
            comicinfo=f"<ComicInfo>{info}</ComicInfo>" if fields else None,
            size=(40 + self.files, 60),
        )

    def scan(self) -> None:
        for library_id in self.libraries.values():
            self.queue.enqueue("scan", {"library_id": library_id}, Lane.SCAN)
            job = self.queue.claim(Lane.SCAN, "test")
            # Removing a library queues a tidy-up ahead of it, which these tests leave be.
            while job is not None and job.kind != "scan":
                self.queue.finish(job)
                job = self.queue.claim(Lane.SCAN, "test")
            assert job is not None
            self._run(job)

    def _run(self, job: Job) -> None:
        context = JobContext(self.queue, job, threading.Event(), progress_interval=0)
        scanning.scan_library(
            context,
            job.payload,
            uow=SqliteUnitOfWork(self.sessions),
            covers=CoverFiles(self.settings.config_dir),
            drawing=PillowDrawing(Jxl()),
            open_comic=archives.open_comic,
            parse_comicinfo=parse_comicinfo,
            storages=partial(storage_for, libraries_dir=self.settings.libraries_dir),
        )
        self.queue.finish(job)

    def get(self, url: str, **params: Any) -> Any:
        response = self.client.get(url, params=params)
        assert response.status_code == 200, response.text
        return response.json()

    def comics(self, **params: Any) -> list[dict[str, Any]]:
        return self.get("/api/comics", **params)["items"]

    def names(self, **params: Any) -> list[str]:
        return [item["file_name"] for item in self.comics(**params)]

    def id(self, name: str) -> int:
        with self.sessions() as session:
            query = select(Comic.id).where(Comic.relative_path.endswith(name))
            return session.scalars(query).one()

    def progress(self, name: str, page: int, **body: Any) -> dict[str, Any]:
        response = self.client.put(
            f"/api/comics/{self.id(name)}/progress", json={"page": page, **body}
        )
        assert response.status_code == 200, response.text
        return response.json()

    def set_times(self, name: str, added: datetime, **progress: datetime | None) -> None:
        """When a comic was added, and, given ``last_read_at``, what is kept of its reading."""
        with write_transaction(self.sessions) as session:
            comic = session.get_one(Comic, self.id(name))
            comic.added_at = added
            if progress:
                session.add(ReadingProgress(comic_id=comic.id, **progress))

    def set_status(self, name: str, status: FileStatus) -> None:
        with write_transaction(self.sessions) as session:
            comic = session.get_one(Comic, self.id(name))
            comic.file_status = status


@pytest.fixture
def api(engine: Engine, tmp_path: Path) -> Iterator[Catalog]:
    upgrade(engine)
    settings = Settings(config_dir=tmp_path, libraries_dir=tmp_path / "libraries")
    app = create_app(settings)
    with TestClient(app, headers={"X-Tankobox": "1"}) as client:
        auth = app.state.auth
        token = auth.create_admin(auth.issue_setup_code(), "admin", "correct horse battery")
        client.cookies.set("tankobox_session", token)
        yield Catalog(engine, tmp_path, client, app)


def test_series_sorts_by_volume_then_number(api: Catalog) -> None:
    api.add("a.cbz", "manga", Series="Saga", Volume="2", Number="11")
    api.add("b.cbz", "manga", Series="saga", Number="12")
    api.add("c.cbz", "manga", Series="Saga", Volume="1")
    api.add("d.cbz", "manga", Series="Saga", Volume="2", Number="10")
    for name, number in [("e", "10"), ("f", "1"), ("g", "2"), ("h", "1.5")]:
        api.add(f"{name}.cbz", "comics", Series="Ängel", Number=number)
    api.scan()

    assert api.names(sort="series") == [
        f"{n}.cbz" for n in ["f", "h", "g", "e", "c", "d", "a", "b"]
    ]
    assert api.names(sort="series", order="desc") == [
        f"{n}.cbz" for n in ["b", "a", "d", "c", "e", "g", "h", "f"]
    ]


def test_comics_without_a_series_come_last_either_way(api: Catalog) -> None:
    api.add("a.cbz", Series="Alpha")
    api.add("b.cbz", Series="Beta")
    api.scan()
    with write_transaction(api.sessions) as session:
        session.execute(text("UPDATE comic SET series_sort = NULL WHERE relative_path = 'a.cbz'"))

    assert api.names() == ["b.cbz", "a.cbz"]
    assert api.names(order="desc") == ["b.cbz", "a.cbz"]


def test_title_added_and_last_read_sorts(api: Catalog) -> None:
    api.add("a.cbz", Title="Zed")
    api.scan()
    api.add("b.cbz", Title="Part 10")
    api.scan()
    api.add("c.cbz", Title="part 9")
    api.add("d.cbz")
    api.scan()

    assert api.names(sort="title") == ["d.cbz", "c.cbz", "b.cbz", "a.cbz"]
    assert api.names(sort="added")[-2:] == ["b.cbz", "a.cbz"]
    assert api.names(sort="added", order="asc")[:2] == ["a.cbz", "b.cbz"]

    api.progress("b.cbz", 1)
    api.progress("a.cbz", 1)

    assert api.names(sort="last_read") == ["a.cbz", "b.cbz", "d.cbz", "c.cbz"]
    assert api.names(sort="last_read", order="asc") == ["b.cbz", "a.cbz", "d.cbz", "c.cbz"]


def test_status_changed_sort(api: Catalog) -> None:
    for name in "abcd":
        api.add(f"{name}.cbz", pages=5)
    api.scan()
    api.progress("b.cbz", 1)
    api.progress("a.cbz", 1)
    # Another page of b moves when it was last read, and not when its status changed.
    changed = api.progress("b.cbz", 2)["status_changed_at"]

    assert api.names(sort="status_changed") == ["a.cbz", "b.cbz", "c.cbz", "d.cbz"]
    assert api.names(sort="status_changed", order="asc") == ["b.cbz", "a.cbz", "c.cbz", "d.cbz"]
    assert api.names(sort="last_read")[:2] == ["b.cbz", "a.cbz"]

    read = api.progress("b.cbz", 0, finished=True)
    assert read["status_changed_at"] > changed
    assert api.names(sort="status_changed")[0] == "b.cbz"


def test_paging_is_stable_over_ties(api: Catalog) -> None:
    for name in "abcde":
        api.add(f"{name}.cbz", Series="Same", Title="Same")
    api.scan()

    pages = [api.get("/api/comics", offset=offset, limit=2) for offset in (0, 2, 4)]

    assert [page["total"] for page in pages] == [5, 5, 5]
    ids = [item["id"] for page in pages for item in page["items"]]
    assert ids == sorted(ids) and len(set(ids)) == 5


def test_a_later_sort_orders_what_ties_by_series(api: Catalog) -> None:
    for name, series, volume, title in [
        ("a", "Beta", "1", "Apple"),
        ("b", "Alpha", "2", "Cherry"),
        ("c", "alpha", "1", "Banana"),
        ("d", "Alpha", "3", "Apple"),
    ]:
        api.add(f"{name}.cbz", "manga", Series=series, Volume=volume, Title=title)
    api.scan()

    # The series alone ties, so the volumes don't count before the title does.
    both = ["asc", "asc"]
    assert api.names(sort=["series", "title"], order=both) == ["d.cbz", "c.cbz", "b.cbz", "a.cbz"]
    assert api.names(sort=["series", "title"], order=["asc", "desc"]) == [
        "b.cbz", "c.cbz", "d.cbz", "a.cbz",
    ]  # fmt: skip
    # The last sort compares all that it does alone.
    assert api.names(sort=["title", "series"], order=both) == [
        "d.cbz", "a.cbz", "c.cbz", "b.cbz",
    ]  # fmt: skip


def test_what_ties_after_several_sorts_is_by_series_volume_number_and_title(api: Catalog) -> None:
    for name, fields in [
        ("a", {"Series": "Beta", "Volume": "1"}),
        ("b", {"Series": "Alpha", "Volume": "2"}),
        ("c", {}),
        ("d", {"Series": "Alpha", "Volume": "1", "Number": "2"}),
        ("e", {"Series": "Alpha", "Volume": "1", "Number": "1"}),
    ]:
        api.add(f"{name}.cbz", "manga", **fields)
    api.scan()
    with write_transaction(api.sessions) as session:
        session.execute(text("UPDATE comic SET series_sort = NULL WHERE relative_path = 'c.cbz'"))

    # None has been read, so both sorts tie them all. Comics with no series come last.
    for order in (["asc", "asc"], ["desc", "desc"]):
        assert api.names(sort=["last_read", "status_changed"], order=order) == [
            "e.cbz", "d.cbz", "b.cbz", "a.cbz", "c.cbz",
        ]  # fmt: skip


@pytest.mark.parametrize(
    ("offset", "first_day_ties"), [(None, False), (0, False), (-60, True), (60, True)]
)
def test_a_date_that_another_sort_follows_ties_by_the_day_the_person_sees(
    api: Catalog, offset: int | None, first_day_ties: bool
) -> None:
    api.add("early.cbz", Title="B")
    api.add("late.cbz", Title="A")
    api.scan()
    # Half an hour either side of midnight in UTC, and both on one day an hour east or west.
    api.set_times("early.cbz", datetime(2026, 3, 1, 23, 30, tzinfo=UTC))
    api.set_times("late.cbz", datetime(2026, 3, 2, 0, 30, tzinfo=UTC))
    extra = {} if offset is None else {"utc_offset": offset}

    by_day_then_title = api.names(sort=["added", "title"], order=["asc", "asc"], **extra)

    expected = ["late.cbz", "early.cbz"] if first_day_ties else ["early.cbz", "late.cbz"]
    assert by_day_then_title == expected
    # Alone, or last, the time counts to the moment.
    assert api.names(sort="added", order="asc", **extra) == ["early.cbz", "late.cbz"]
    assert api.names(sort=["title", "added"], order=["asc", "asc"], **extra) == [
        "late.cbz", "early.cbz",
    ]  # fmt: skip


@pytest.mark.parametrize("sort", ["last_read", "status_changed"])
@pytest.mark.parametrize("order", ["asc", "desc"])
def test_comics_without_a_value_stay_last_in_any_place_among_sorts(
    api: Catalog, sort: str, order: str
) -> None:
    api.add("never.cbz", Title="A", Series="S")
    api.add("once.cbz", Title="B", Series="S")
    api.scan()
    when = datetime(2026, 3, 1, 12, tzinfo=UTC)
    api.set_times("once.cbz", when, last_read_at=when, status_changed_at=when)

    for sorts, orders in [([sort, "title"], [order, "asc"]), (["series", sort], ["asc", order])]:
        assert api.names(sort=sorts, order=orders) == ["once.cbz", "never.cbz"], sorts


@pytest.mark.parametrize("sorts", [["series", "title"], ["added", "series", "last_read"]])
def test_pages_through_ties_of_several_sorts_neither_repeat_nor_miss(
    api: Catalog, sorts: list[str]
) -> None:
    for name in "abcdefg":
        api.add(f"{name}.cbz", Series="Same", Title="Same")
    api.scan()

    order = ["asc"] * len(sorts)
    pages = [
        api.get("/api/comics", sort=sorts, order=order, offset=at, limit=2) for at in (0, 2, 4, 6)
    ]

    ids = [item["id"] for page in pages for item in page["items"]]
    assert len(ids) == len(set(ids)) == 7


@pytest.mark.parametrize(
    "params",
    [
        {"sort": "size"},
        {"sort": ["title", "size"]},
        {"sort": ["title", "added", "title"]},
        {"sort": "title", "order": ["asc", "desc"]},
        {"order": ["asc", "desc"]},
        {"sort": ["title", "added"]},
        {"sort": ["title", "added"], "order": "asc"},
        {"sort": ["title", "added", "series"], "order": ["asc", "desc"]},
        {"sort": ["title", "added"], "order": ["asc", "up"]},
        {"utc_offset": 841},
        {"utc_offset": -841},
        {"utc_offset": "east"},
        {"order": "up"},
        {"status": "lost"},
        {"limit": 0},
        {"limit": 201},
        {"offset": -1},
        {"offset": 2**63},
        {"library": 0},
        {"q": "a" * 201},
        {"series": "a" * 1001},
    ],
)
def test_bad_parameters_are_refused(api: Catalog, params: dict[str, Any]) -> None:
    assert api.client.get("/api/comics", params=params).status_code == 422


def test_search_covers_every_listed_field(api: Catalog) -> None:
    api.add(
        "Filename Word.cbz",
        Series="Seriesword",
        Title="Titleword",
        Number="417",
        Publisher="Publisherword",
        Writer="Writerword",
        CoverArtist="Artistword",
        Characters="Characterword",
        Tags="Tagword",
        Summary="Summaryword",
    )
    api.add("other.cbz", Series="Other")
    api.scan()

    for word in ["Seriesword", "Titleword", "417", "Publisherword", "Writerword", "Artistword"]:
        assert api.names(q=word) == ["Filename Word.cbz"], word
    for word in ["Characterword", "Tagword", "Filename"]:
        assert api.names(q=word) == ["Filename Word.cbz"], word
    # Every word must match, anywhere among the fields, and each as a prefix.
    assert api.names(q="seriesw titlew") == ["Filename Word.cbz"]
    assert api.names(q="seriesword absent") == []
    assert api.names(q="Summaryword") == []
    assert api.get("/api/comics", q="seriesword")["total"] == 1


@pytest.mark.parametrize("q", ['"', "a AND", "*", "進撃", "spider-man", "é", "NEAR(", "%", "_"])
def test_odd_searches_never_fail(api: Catalog, q: str) -> None:
    api.add("a.cbz", Series="Saga")
    api.scan()

    api.comics(q=q)
    api.get("/api/series", q=q)


@pytest.mark.parametrize("q", ['"', "*", "%", "---"])
def test_a_search_for_nothing_searchable_finds_nothing(api: Catalog, q: str) -> None:
    api.add("a.cbz", Series="Saga")
    api.scan()

    assert api.comics(q=q) == []
    assert len(api.comics(q=" ")) == 1


def test_accents_case_and_width_do_not_matter(api: Catalog) -> None:
    api.add("a.cbz", Series="Astérix")
    api.add("b.cbz", Series="ＳＰＹ ｘ ＦＡＭＩＬＹ")
    api.scan()

    assert api.names(q="ASTERIX") == ["a.cbz"]
    assert api.names(q=unicodedata.normalize("NFD", "astérix")) == ["a.cbz"]
    assert api.names(q="family spy") == ["b.cbz"]
    assert api.names(q="ＡＳＴＥ") == ["a.cbz"]


def test_japanese_partial_title_is_found(api: Catalog) -> None:
    api.add("a.cbz", "manga", Series="進撃の巨人")
    api.add("進撃の巨人v07.cbz", "manga", Series="Other")
    api.add("c.cbz", "manga", Series="ハンター", Writer="冨樫義博")
    api.scan()

    for q in ("巨人", "人", "の巨人", "進撃の巨人"):
        assert sorted(api.names(q=q)) == ["a.cbz", "進撃の巨人v07.cbz"], q
    assert api.names(q="巨人 v07") == ["進撃の巨人v07.cbz"]
    assert api.names(q="ﾊﾝﾀｰ 義博") == ["c.cbz"]
    assert api.names(q="人巨") == []


def test_reading_direction(api: Catalog) -> None:
    api.add("m.cbz", "manga")
    api.add("flipped.cbz", "manga", Manga="No")
    api.add("c.cbz")
    api.add("rtl.cbz", Manga="YesAndRightToLeft")
    api.scan()

    directions = {item["file_name"]: item["reading_direction"] for item in api.comics()}

    assert directions == {"m.cbz": "rtl", "flipped.cbz": "ltr", "c.cbz": "ltr", "rtl.cbz": "rtl"}
    assert api.get(f"/api/comics/{api.id('m.cbz')}")["reading_direction"] == "rtl"


def test_an_item_has_what_a_grid_cell_needs_from_a_fixed_number_of_queries(api: Catalog) -> None:
    api.add("a.cbz", "manga", Series="Saga", Title="One", Volume="1", Number="2")
    api.scan()
    statements: list[str] = []

    def record(*args: Any) -> None:
        statements.append(args[2])

    event.listen(api.app.state.engine, "before_cursor_execute", record)
    api.progress("a.cbz", 1)
    statements.clear()
    (item,) = api.comics()
    one = len(statements)
    for index in range(5):
        api.add(f"more{index}.cbz", "manga")
    api.scan()
    statements.clear()
    api.comics()

    assert len(statements) == one
    with api.sessions() as session:
        stored = session.get_one(Comic, item["id"])
    assert item == {
        "id": stored.id,
        "library_id": api.library("manga"),
        "title": "One",
        "series": "Saga",
        "volume": "1",
        "number": "2",
        "file_name": "a.cbz",
        "page_count": 3,
        "file_status": "present",
        "fingerprint": stored.fingerprint,
        "reading_direction": "rtl",
        "progress": {
            "page": 1,
            "finished": False,
            "last_read_at": item["progress"]["last_read_at"],
            "status_changed_at": item["progress"]["status_changed_at"],
            "status": "in_progress",
        },
        "added_at": item["added_at"],
        "read_count": 0,
    }
    for time in (item["added_at"], item["progress"]["status_changed_at"]):
        assert datetime.fromisoformat(time).utcoffset() == timedelta(0)


def test_status_filters(api: Catalog) -> None:
    for name in ["new", "half", "done", "gone", "bad"]:
        api.add(f"{name}.cbz", Series=name)
    api.scan()
    api.progress("half.cbz", 1)
    api.progress("done.cbz", 2)
    api.set_status("gone.cbz", FileStatus.MISSING)
    api.set_status("bad.cbz", FileStatus.UNREADABLE)

    assert api.names(status="unread") == ["bad.cbz", "gone.cbz", "new.cbz"]
    assert api.names(status="in_progress") == ["half.cbz"]
    assert api.names(status="read") == ["done.cbz"]
    assert api.names(status="missing") == ["gone.cbz"]
    assert api.names(status="unreadable") == ["bad.cbz"]
    # Missing comics stay in the list, marked.
    listed = {item["file_name"]: item["file_status"] for item in api.comics()}
    assert listed["gone.cbz"] == "missing"


def test_series_are_grouped_and_each_can_be_selected(api: Catalog) -> None:
    api.add("s2.cbz", Series="SAGA", Number="2")
    api.add("s1.cbz", Series="Saga", Number="1")
    api.add("s3.cbz", Series="Saga", Number="3")
    api.add("a.cbz", Series="Astérix")
    api.add("b.cbz", "manga", Series="Saga")
    api.add("n.cbz", Series="Zed")
    api.scan()
    with write_transaction(api.sessions) as session:
        session.execute(text("DELETE FROM comic_field WHERE value = 'Zed'"))
        session.execute(text("UPDATE comic SET series_sort = NULL WHERE relative_path = 'n.cbz'"))
    api.set_status("s1.cbz", FileStatus.UNREADABLE)
    api.progress("s3.cbz", 2)

    listed = api.get("/api/series", library=api.library())

    assert listed["total"] == 3
    assert [(g["series"], g["count"], g["unread"]) for g in listed["items"]] == [
        ("Astérix", 1, 1),
        ("Saga", 3, 2),
        (None, 1, 1),
    ]
    saga = listed["items"][1]
    # The first that can be read.
    assert saga["cover_comic_id"] == api.id("s2.cbz")
    assert saga["cover_fingerprint"]
    assert api.names(library=api.library(), series="saga") == ["s1.cbz", "s2.cbz", "s3.cbz"]
    assert api.names(series="") == ["n.cbz"]
    assert api.names(series="SAG") == []
    assert api.get("/api/series", limit=1, offset=1)["items"][0]["series"] == "Saga"
    assert api.get("/api/series", q="aster")["total"] == 1


def test_a_series_with_nothing_readable_has_no_cover(api: Catalog) -> None:
    api.add("a.cbz", Series="Saga")
    api.scan()
    api.set_status("a.cbz", FileStatus.MISSING)

    (group,) = api.get("/api/series")["items"]

    assert (group["cover_comic_id"], group["cover_fingerprint"]) == (None, None)


def test_details(api: Catalog) -> None:
    api.add("a.cbz", Series="Saga", Writer="Someone")
    api.scan()
    api.progress("a.cbz", 1)

    detail = api.get(f"/api/comics/{api.id('a.cbz')}")

    assert detail["fields"]["Writer"] == {"value": "Someone", "source": "file", "locked": False}
    assert detail["fields"]["Series"]["source"] == "file"
    assert detail["relative_path"] == "a.cbz"
    assert detail["format"] == "cbz"
    assert detail["page_count"] == 3
    assert detail["size"] > 0 and detail["modified_at"] and detail["added_at"]
    assert detail["progress"]["page"] == 1
    assert detail["library_id"] == api.library()
    assert api.client.get("/api/comics/999").json()["code"] == "comic_not_found"


def test_a_displaced_comic_never_shows_its_placeholder_path(api: Catalog) -> None:
    api.add("Old Name.cbz", Series="Saga")
    api.scan()
    with write_transaction(api.sessions) as session:
        session.execute(text("UPDATE comic SET relative_path = '/' || id || '/' || relative_path"))

    assert api.names() == ["Old Name.cbz"]
    assert api.get(f"/api/comics/{api.comics()[0]['id']}")["relative_path"] == "Old Name.cbz"


def detail(api: Catalog, name: str) -> dict[str, Any]:
    return api.get(f"/api/comics/{api.id(name)}")


def test_reading_again_puts_a_comic_in_progress_and_the_end_counts_it_again(api: Catalog) -> None:
    api.add("a.cbz", pages=5)
    api.scan()
    turn = partial(api.progress, "a.cbz", reader="tab")

    first = turn(4, sequence=1, reading="one", v=detail(api, "a.cbz")["fingerprint"])
    assert (first["status"], first["finished"]) == ("read", True)
    print_ = detail(api, "a.cbz")["fingerprint"]
    back = turn(2, sequence=2, reading="one", v=print_)
    assert (back["status"], back["finished"]) == ("read", True)
    again = turn(1, sequence=3, reading="two", v=print_)
    assert (again["status"], again["finished"]) == ("in_progress", False)
    assert again["status_changed_at"] > first["status_changed_at"]
    top = turn(0, sequence=4, reading="two", v=print_)
    assert top["status"] == "in_progress"
    assert api.names(status="in_progress") == ["a.cbz"]
    assert api.names(status="read") == api.names(status="unread") == []
    assert len(detail(api, "a.cbz")["reads"]) == 1

    for sequence in (5, 6):
        end = turn(4, sequence=sequence, reading="two", v=print_)
    assert end["status"] == "read"
    reads = detail(api, "a.cbz")["reads"]
    assert len(reads) == 2 and reads == sorted(reads, reverse=True)
    for time in reads:
        assert datetime.fromisoformat(time).utcoffset() == timedelta(0)


def test_each_listed_comic_says_how_often_it_was_read(api: Catalog) -> None:
    api.add("a.cbz")
    api.add("b.cbz")
    api.scan()
    for finished in (True, False, True):
        api.progress("a.cbz", 0, finished=finished)

    items = api.get("/api/comics")["items"]

    assert {item["file_name"]: item["read_count"] for item in items} == {"a.cbz": 2, "b.cbz": 0}


def test_marks_count_a_read_once_and_keep_the_history(api: Catalog) -> None:
    api.add("a.cbz")
    api.scan()

    api.progress("a.cbz", 2, finished=True)
    api.progress("a.cbz", 2, finished=True)
    assert len(detail(api, "a.cbz")["reads"]) == 1

    unread = api.progress("a.cbz", 0, finished=False)

    assert unread["status"] == "unread"
    assert len(detail(api, "a.cbz")["reads"]) == 1
    api.progress("a.cbz", 2, finished=True)
    assert len(detail(api, "a.cbz")["reads"]) == 2


def test_an_end_the_reader_has_since_left_is_kept_in_the_history(api: Catalog) -> None:
    api.add("a.cbz", pages=5)
    api.scan()
    print_ = detail(api, "a.cbz")["fingerprint"]
    turn = partial(api.progress, "a.cbz", reader="tab", v=print_)
    turn(2, sequence=2, reading="two")

    owed = turn(4, sequence=3, reading="one", finished=True, past=True)
    # The same one, overtaken on the way.
    late = turn(4, sequence=1, reading="one")

    assert owed["page"] == late["page"] == 2
    assert late["status"] == "in_progress"
    assert len(detail(api, "a.cbz")["reads"]) == 1


def test_progress_is_clamped_and_finishes_on_last_page(api: Catalog) -> None:
    api.add("a.cbz", pages=5)
    api.scan()

    first = api.progress("a.cbz", 2)
    assert first | {"last_read_at": 0, "status_changed_at": 0} == {
        "status": "in_progress",
        "page": 2,
        "finished": False,
        "last_read_at": 0,
        "status_changed_at": 0,
    }
    last = api.progress("a.cbz", 99)
    assert (last["page"], last["finished"]) == (4, True)
    # Looking back at an earlier page does not make it unfinished.
    back = api.progress("a.cbz", 0)
    assert (back["page"], back["finished"]) == (0, True)
    assert api.progress("a.cbz", 1, finished=False)["finished"] is False
    assert api.progress("a.cbz", 4, finished=False)["finished"] is False
    assert api.progress("a.cbz", 0, finished=True)["finished"] is True


def test_progress_is_kept_when_the_page_count_is_unknown(api: Catalog) -> None:
    api.add("a.cbz")
    api.scan()
    with write_transaction(api.sessions) as session:
        session.get_one(Comic, api.id("a.cbz")).page_count = None

    stored = api.progress("a.cbz", 40)

    assert (stored["page"], stored["finished"]) == (40, False)


def test_a_late_request_does_not_undo_a_newer_one(api: Catalog) -> None:
    api.add("a.cbz", pages=9)
    api.scan()
    api.progress("a.cbz", 5, reader="tab", sequence=2)

    late = api.progress("a.cbz", 3, reader="tab", sequence=1)

    assert late["page"] == 5
    assert api.progress("a.cbz", 4, reader="tab", sequence=3)["page"] == 4
    # Another reader, such as the same comic opened again, counts from the start.
    assert api.progress("a.cbz", 1, reader="other", sequence=0)["page"] == 1
    assert api.progress("a.cbz", 6)["page"] == 6


def test_progress_past_the_last_page_is_shown_on_it(api: Catalog) -> None:
    api.add("a.cbz", pages=9)
    api.scan()
    api.progress("a.cbz", 7, reader="tab", sequence=1)
    comic_id = api.id("a.cbz")
    with write_transaction(api.sessions) as session:
        session.get_one(Comic, comic_id).page_count = 3

    assert api.get(f"/api/comics/{comic_id}")["progress"]["page"] == 2
    assert api.comics()[0]["progress"]["page"] == 2
    assert api.progress("a.cbz", 0, reader="tab", sequence=1)["page"] == 2
    # What was stored is kept, in case the longer file comes back.
    with api.sessions() as session:
        assert session.get_one(ReadingProgress, comic_id).last_page == 7


def test_a_report_with_no_reader_does_not_let_an_old_one_back_in(api: Catalog) -> None:
    api.add("a.cbz", pages=9)
    api.scan()
    api.progress("a.cbz", 5, reader="tab", sequence=2)
    assert api.progress("a.cbz", 6)["page"] == 6

    assert api.progress("a.cbz", 3, reader="tab", sequence=1)["page"] == 6


def test_a_comic_whose_library_goes_while_it_is_read_is_no_error(api: Catalog) -> None:
    api.add("a.cbz")
    api.scan()
    comic_id = api.id("a.cbz")
    gone = False

    def remove(connection: Any, cursor: Any, statement: str, *args: Any) -> None:
        nonlocal gone
        if not gone and "FROM comic" in statement:
            gone = True
            other = sqlite3.connect(api.engine.url.database or "")
            other.execute("PRAGMA foreign_keys=ON")
            with other:
                other.execute("DELETE FROM library")
            other.close()

    event.listen(api.app.state.engine, "after_cursor_execute", remove)

    response = api.client.get(f"/api/comics/{comic_id}")

    assert gone
    assert response.status_code in (200, 404), response.text


@pytest.mark.parametrize(
    "body", [{}, {"page": -1}, {"page": 2**31}, {"page": 1, "reader": "a" * 65}]
)
def test_bad_progress_is_refused(api: Catalog, body: dict[str, Any]) -> None:
    api.add("a.cbz")
    api.scan()

    response = api.client.put(f"/api/comics/{api.id('a.cbz')}/progress", json=body)

    assert response.status_code == 422


def test_a_page_of_a_replaced_file_is_refused(api: Catalog) -> None:
    api.add("a.cbz", pages=6)
    api.scan()
    comic_id = api.id("a.cbz")
    url = f"/api/comics/{comic_id}/progress"
    old = api.get(f"/api/comics/{comic_id}")["fingerprint"]
    assert api.client.put(url, json={"page": 1, "v": old}).status_code == 200
    api.add("a.cbz", pages=3)
    api.scan()

    response = api.client.put(url, json={"page": 4, "v": old, "reader": "tab", "sequence": 9})

    assert (response.status_code, response.json()["code"]) == (409, "file_changed")
    with api.sessions() as session:
        stored = session.get_one(ReadingProgress, comic_id)
        assert (stored.last_page, stored.finished, stored.reader) == (1, False, None)


def test_a_page_of_the_file_that_is_there_is_stored(api: Catalog) -> None:
    api.add("a.cbz", pages=3)
    api.scan()
    comic_id = api.id("a.cbz")
    current = api.get(f"/api/comics/{comic_id}")["fingerprint"]

    response = api.client.put(f"/api/comics/{comic_id}/progress", json={"page": 2, "v": current})

    assert (response.status_code, response.json()["finished"]) == (200, True)


def test_an_old_place_does_not_replace_a_newer_reading_elsewhere(api: Catalog) -> None:
    api.add("a.cbz", pages=9)
    api.scan()
    api.progress("a.cbz", 1, reader="here", sequence=1, reading="r1")
    # Read elsewhere to the same page as the place that waits here, and past the end of nothing.
    theirs = api.progress("a.cbz", 3, reader="there", sequence=1, reading="r2")

    late = api.progress("a.cbz", 3, reader="here", sequence=3, reading="r1", age=60_000, heard=1)

    assert late == theirs
    with api.sessions() as session:
        assert session.get_one(ReadingProgress, api.id("a.cbz")).reader == "there"


def test_a_place_made_after_the_reading_elsewhere_is_stored(api: Catalog) -> None:
    api.add("a.cbz", pages=9)
    api.scan()
    api.progress("a.cbz", 5, reader="there", sequence=1)

    mine = api.progress("a.cbz", 2, reader="here", sequence=1, age=0, heard=0)

    assert mine["page"] == 2


@pytest.mark.parametrize("body", [{"age": -1}, {"age": 10**13}, {"heard": -1}])
def test_a_report_of_an_impossible_age_is_refused(api: Catalog, body: dict[str, Any]) -> None:
    response = api.client.put("/api/comics/1/progress", json={"page": 1, **body})

    assert response.status_code == 422


def test_a_fingerprint_for_an_unknown_comic_is_still_not_found(api: Catalog) -> None:
    response = api.client.put("/api/comics/9/progress", json={"page": 1, "v": "v1:gone"})

    assert response.status_code == 404


def test_progress_and_removal_of_an_unknown_comic(api: Catalog) -> None:
    assert api.client.put("/api/comics/9/progress", json={"page": 1}).status_code == 404
    assert api.client.delete("/api/comics/9").status_code == 404


@pytest.mark.parametrize("status", [FileStatus.PRESENT, FileStatus.UNREADABLE])
def test_present_comic_cannot_be_removed(api: Catalog, status: FileStatus) -> None:
    api.add("a.cbz")
    api.scan()
    api.set_status("a.cbz", status)

    response = api.client.delete(f"/api/comics/{api.id('a.cbz')}")

    assert (response.status_code, response.json()["code"]) == (409, "comic_not_missing")
    assert api.names() == ["a.cbz"]


def test_removing_a_missing_comic_removes_only_its_records(api: Catalog) -> None:
    api.add("gone.cbz", Series="進撃の巨人")
    api.add("kept.cbz", Series="Saga")
    api.scan()
    api.progress("gone.cbz", 1)
    api.set_status("gone.cbz", FileStatus.MISSING)

    response = api.client.delete(f"/api/comics/{api.id('gone.cbz')}")

    assert response.status_code == 204
    assert (api.folder() / "gone.cbz").exists()
    assert api.names() == ["kept.cbz"]
    with api.sessions() as session:
        for table in ("comic_search", "comic_search_trigram"):
            assert session.scalar(text(f"SELECT count(*) FROM {table}")) == 1
        for table in ("comic_field", "reading_progress"):
            query = f"SELECT count(*) FROM {table} WHERE comic_id NOT IN (SELECT id FROM comic)"
            assert session.scalar(text(query)) == 0


def test_the_index_follows_the_scanner(api: Catalog) -> None:
    api.add("first.cbz", Series="Before")
    api.scan()
    (api.folder() / "first.cbz").rename(api.folder() / "second.cbz")
    api.scan()

    assert api.names(q="second") == ["second.cbz"]
    assert api.names(q="first") == []

    api.add("second.cbz", Series="After", pages=4)
    api.scan()
    assert api.names(q="after") == ["second.cbz"]
    assert api.names(q="before") == []


def test_changing_the_library_type_reindexes(api: Catalog) -> None:
    api.library()
    make_cbz(api.folder() / "Title c021.cbz")
    api.scan()
    assert api.names(q="c021") == ["Title c021.cbz"]
    assert api.comics()[0]["number"] is None

    with write_transaction(api.sessions) as session:
        session.get_one(Library, api.library()).type = LibraryType.MANGA
    api.scan()

    assert api.names(q="21") == ["Title c021.cbz"]


def test_a_new_comic_does_not_inherit_the_index_of_a_removed_one(api: Catalog) -> None:
    api.add("a.cbz", Series="Removedword")
    api.scan()
    api.client.delete(f"/api/libraries/{api.library()}")
    api.libraries.clear()
    (api.folder() / "a.cbz").unlink()
    api.add("b.cbz", Series="Fresh")
    api.scan()

    assert api.comics(q="removedword") == []
    assert api.names(q="fresh") == ["b.cbz"]


@pytest.mark.parametrize(
    ("method", "url"),
    [
        ("GET", "/api/comics"),
        ("GET", "/api/series"),
        ("GET", "/api/comics/1"),
        ("PUT", "/api/comics/1/progress"),
        ("DELETE", "/api/comics/1"),
    ],
)
def test_signing_in_is_needed(api: Catalog, method: str, url: str) -> None:
    api.client.cookies.clear()

    assert api.client.request(method, url, json={"page": 1}).status_code == 401
