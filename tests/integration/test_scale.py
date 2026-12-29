"""The speed targets at 20,000 comics, for the slowest reasonable requests too.

Rows are written straight to the database, without any files. ``pytest -s`` shows the timings.
"""

import random
import time
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import insert, text

from tankobox.config import Settings
from tankobox.domain.comic import ComicFormat, FileStatus, LibraryType, Source
from tankobox.domain.search import SEARCH_COLUMNS, search_document, sort_keys
from tankobox.infrastructure.db import make_engine, session_factory, upgrade
from tankobox.infrastructure.tables import Comic, ComicField, Library, ReadingProgress
from tankobox.web.app import create_app

COMICS = 20_000
# The target for a search, and well inside the two seconds for the grid.
LIMIT_SECONDS = 0.5

_WORDS = "spider man saga amazing uncanny night city astérix batman hellboy monster blade".split()  # noqa: SIM905
_KANJI = "進撃巨人鬼滅刃呪術廻戦海賊王名探偵約束国物語世界戦記少女魔法学園"
_WRITERS = ["Stan Lee", "冨樫義博", "Alan Moore", "尾田栄一郎", "Brian K. Vaughan"]


def _series(random_: random.Random, japanese: bool) -> str:
    if japanese:
        return "".join(random_.choices(_KANJI, k=5))
    return " ".join(random_.choices(_WORDS, k=3)).title()


def _fill(path: Path) -> None:
    engine = make_engine(path)
    upgrade(engine)
    chosen = random.Random(1)
    names = [_series(chosen, index % 2 == 0) for index in range(1500)]
    names[0] = "進撃の巨人"
    now = datetime(2026, 1, 1, tzinfo=UTC)
    comics, fields, progress, words, unspaced = [], [], [], [], []
    for comic_id in range(1, COMICS + 1):
        series = chosen.choice(names)
        values = {
            "Series": series,
            "Number": str(chosen.randrange(1, 200)),
            "Writer": chosen.choice(_WRITERS),
            "Publisher": "Publisher " + chosen.choice(_WORDS),
        }
        if comic_id % 2:
            values["Volume"] = str(chosen.randrange(1, 20))
        if comic_id % 3 == 0:
            values["Title"] = _series(chosen, comic_id % 2 == 0)
        library = 1 + comic_id % 2
        name = f"{series} {comic_id}.cbz"
        series_sort, volume_sort, number_sort, title_sort = sort_keys(values, name)
        status = FileStatus.PRESENT
        if comic_id % 97 == 0:
            status = FileStatus.MISSING
        elif comic_id % 89 == 0:
            status = FileStatus.UNREADABLE
        comics.append(
            {
                "id": comic_id,
                "library_id": library,
                "relative_path": name,
                "disk_path": name,
                "format": ComicFormat.CBZ,
                "size": 1,
                "mtime_ns": 1,
                "page_count": 20,
                "fingerprint": f"{comic_id:064x}",
                "file_status": status,
                "added_at": now + timedelta(seconds=chosen.randrange(10**7)),
                "series_sort": series_sort,
                "volume_sort": volume_sort,
                "number_sort": number_sort,
                "title_sort": title_sort,
            }
        )
        fields += [
            {"comic_id": comic_id, "name": k, "value": v, "source": Source.FILE, "locked": False}
            for k, v in values.items()
        ]
        if comic_id % 4 == 0:
            progress.append(
                {
                    "comic_id": comic_id,
                    "last_page": chosen.randrange(20),
                    "finished": comic_id % 8 == 0,
                    "last_read_at": now + timedelta(seconds=chosen.randrange(10**7)),
                    "status_changed_at": now + timedelta(seconds=chosen.randrange(10**7)),
                }
            )
        columns, plain = search_document(values, name)
        words.append({"id": comic_id, **columns})
        unspaced.append({"id": comic_id, "text": plain})
    columns_named = ", ".join(SEARCH_COLUMNS)
    values_named = ", ".join(f":{c}" for c in SEARCH_COLUMNS)
    with session_factory(engine).begin() as session:
        for library_id, kind in [(1, LibraryType.COMICS), (2, LibraryType.MANGA)]:
            session.add(Library(id=library_id, name=kind, type=kind, root_path=kind))
        session.flush()
        session.execute(insert(Comic), comics)
        session.execute(insert(ComicField), fields)
        session.execute(insert(ReadingProgress), progress)
        session.execute(
            text(f"INSERT INTO comic_search (rowid, {columns_named}) VALUES (:id, {values_named})"),
            words,
        )
        session.execute(
            text("INSERT INTO comic_search_trigram (rowid, text) VALUES (:id, :text)"), unspaced
        )
    engine.dispose()


@pytest.fixture(scope="module")
def api_with_20000(tmp_path_factory: pytest.TempPathFactory) -> Iterator[TestClient]:
    config = tmp_path_factory.mktemp("scale")
    settings = Settings(config_dir=config, libraries_dir=config / "libraries")
    _fill(settings.database_path)
    with TestClient(create_app(settings), headers={"X-Tankobox": "1"}) as client:
        auth = client.app.state.auth  # type: ignore[attr-defined]
        token = auth.create_admin(auth.issue_setup_code(), "admin", "correct horse battery")
        client.cookies.set("tankobox_session", token)
        yield client


def timed(client: TestClient, url: str) -> float:
    best = float("inf")
    for _ in range(3):
        started = time.perf_counter()
        response = client.get(url)
        best = min(best, time.perf_counter() - started)
        assert response.status_code == 200, response.text
    print(f"{best * 1000:8.1f} ms  {response.json().get('total', ''):>6}  {url}")
    return best


def _url(path: str, **params: Any) -> str:
    return f"{path}?{urlencode(params, doseq=True)}" if params else path


DEEP = COMICS - 200
REQUESTS = [
    _url("/api/comics", limit=200),
    _url("/api/comics", q="spider"),
    *(
        _url("/api/comics", sort=sort, order=order, offset=DEEP, limit=200)
        for sort in ("series", "title", "added", "last_read", "status_changed")
        for order in ("asc", "desc")
    ),
    *(
        _url("/api/comics", sort=sorts.split(","), order=order.split(","), offset=DEEP, limit=200)
        for sorts, order in [
            ("series,title", "asc,desc"),
            ("series,added,title", "desc,asc,asc"),
            ("added,series", "asc,asc"),
            ("status_changed,last_read,title", "desc,asc,desc"),
        ]
    ),
    _url(
        "/api/comics",
        sort=["last_read", "series"],
        order=["desc", "asc"],
        utc_offset=330,
        limit=200,
    ),
    *(
        _url("/api/comics", status=status, limit=200)
        for status in ("unread", "in_progress", "read", "missing", "unreadable")
    ),
    _url("/api/comics", status="unread", sort="last_read", offset=10_000, limit=200),
    _url("/api/comics", library=2, sort="added", offset=9800, limit=200),
    _url("/api/comics", q="s", limit=200),
    _url("/api/comics", q="s", sort="last_read", offset=10_000, limit=200),
    _url("/api/comics", q="a b c m n p s", limit=200),
    _url("/api/comics", q="巨人", limit=200),
    _url("/api/comics", q="人", sort="added", limit=200),
    _url("/api/comics", q="人 王 s", status="unread", limit=200),
    _url("/api/comics", q="進撃の", limit=200),
    _url("/api/comics", q="s 冨樫", limit=200),
    _url("/api/comics", q="x" * 200),
    _url("/api/comics", q=" ".join(f"{a}{b}" for a in "abcdefgh" for b in "abcdefgh")[:200]),
    _url("/api/comics", series="進撃の巨人"),
    _url("/api/series", limit=200),
    _url("/api/series", offset=1300, limit=200),
    _url("/api/series", q="s", limit=200),
    _url("/api/series", q="人", limit=200),
    _url("/api/series", library=1, limit=200),
    "/api/comics/12345",
]


@pytest.mark.slow
@pytest.mark.parametrize("url", REQUESTS)
def test_20000_comics_meet_targets(api_with_20000: TestClient, url: str) -> None:
    assert timed(api_with_20000, url) < LIMIT_SECONDS


@pytest.mark.slow
def test_one_look_for_the_live_updates_is_quick(api_with_20000: TestClient) -> None:
    hub = api_with_20000.app.state.events  # type: ignore[attr-defined]
    started = time.perf_counter()
    hub._read(())
    took = time.perf_counter() - started
    print(f"{took * 1000:8.1f} ms  one poll of the live updates")

    assert took < 0.25


@pytest.mark.slow
def test_progress_and_a_removal_are_quick(api_with_20000: TestClient) -> None:
    for method, url, body in [
        ("PUT", "/api/comics/12345/progress", {"page": 3}),
        ("DELETE", "/api/comics/97", None),
    ]:
        started = time.perf_counter()
        response = api_with_20000.request(method, url, json=body)
        took = time.perf_counter() - started
        print(f"{took * 1000:8.1f} ms  {method} {url}")
        assert response.status_code < 300, response.text
        assert took < LIMIT_SECONDS


@pytest.mark.slow
def test_a_folder_check_of_20000_comics_is_quick(tmp_path: Path) -> None:
    settings = Settings(config_dir=tmp_path, libraries_dir=tmp_path / "libraries")
    engine = make_engine(settings.database_path)
    upgrade(engine)
    with session_factory(engine).begin() as session:
        session.add(Library(id=1, name="Comics", type=LibraryType.COMICS, root_path="comics"))
        session.execute(
            insert(Comic),
            [
                {
                    "id": comic_id,
                    "library_id": 1,
                    "relative_path": f"{comic_id:06}.cbz",
                    "disk_path": f"{comic_id:06}.cbz",
                    "format": ComicFormat.CBZ,
                    "size": 0,
                    "mtime_ns": 0,
                    "file_status": FileStatus.PRESENT,
                    "added_at": datetime(2026, 1, 1, tzinfo=UTC),
                }
                for comic_id in range(1, COMICS + 1)
            ],
        )
    engine.dispose()
    # The check opens no file, so empty ones do: the listing and the comparison are
    # what must stay quick.
    moved = settings.libraries_dir / "moved"
    moved.mkdir(parents=True)
    for comic_id in range(1, COMICS + 1):
        (moved / f"{comic_id:06}.cbz").write_bytes(b"")
    with TestClient(create_app(settings), headers={"X-Tankobox": "1"}) as client:
        auth = client.app.state.auth  # type: ignore[attr-defined]
        token = auth.create_admin(auth.issue_setup_code(), "admin", "correct horse battery")
        client.cookies.set("tankobox_session", token)
        started = time.perf_counter()
        response = client.post("/api/libraries/1/folder-check", json={"path": "moved"})
        took = time.perf_counter() - started
    print(f"{took * 1000:8.1f} ms  folder check of {COMICS} comics")
    assert response.status_code == 201, response.text
    assert response.json()["found"] == COMICS
    assert took < 2.0
