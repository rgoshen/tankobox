import errno
import os
import threading
import unicodedata
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event, func, select, text
from sqlalchemy.exc import OperationalError

from tankobox.application.jobs import Job, JobContext, JobQueue, JobState, JobStopped, Lane
from tankobox.config import Settings
from tankobox.domain.comic import ComicFormat, FileStatus, LibraryType
from tankobox.infrastructure import storage
from tankobox.infrastructure.db import session_factory, upgrade, write_transaction
from tankobox.infrastructure.storage import LocalStorage, WriteAccess
from tankobox.infrastructure.tables import Comic, Library
from tankobox.infrastructure.unit_of_work import SqliteRepositories, SqliteUnitOfWork
from tankobox.web.app import create_app

needs_permissions = pytest.mark.skipif(
    os.geteuid() == 0, reason="root can read and write whatever the permissions say"
)


@pytest.fixture
def libraries(tmp_path: Path) -> Path:
    path = tmp_path / "libraries"
    path.mkdir()
    return path


@pytest.fixture
def app(engine: Engine, tmp_path: Path, libraries: Path) -> FastAPI:
    upgrade(engine)
    return create_app(Settings(config_dir=tmp_path, libraries_dir=libraries))


@pytest.fixture
def admin_client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app, headers={"X-Tankobox": "1"}) as client:
        auth = app.state.auth
        token = auth.create_admin(auth.issue_setup_code(), "admin", "correct horse battery")
        client.cookies.set("tankobox_session", token)
        yield client


@pytest.fixture
def queue(engine: Engine) -> JobQueue:
    return JobQueue(SqliteUnitOfWork(session_factory(engine)))


@pytest.fixture
def lock() -> Iterator[Callable[[Path, int], None]]:
    locked: list[Path] = []

    def change(path: Path, mode: int) -> None:
        locked.append(path)
        path.chmod(mode)

    yield change
    for path in locked:
        path.chmod(0o755)


def make(libraries: Path, *folders: str) -> None:
    for folder in folders:
        (libraries / folder).mkdir(parents=True, exist_ok=True)


def add(client: TestClient, path: str, name: str = "Comics", kind: str = "comics"):
    return client.post("/api/libraries", json={"name": name, "type": kind, "path": path})


def dead_mount(monkeypatch: pytest.MonkeyPatch, name: str) -> None:
    """Makes the folder entry ``name`` one that can't be examined, as a lost mount is."""
    real = storage._scan

    class Dead:
        def __init__(self, entry: os.DirEntry[str]) -> None:
            self._entry = entry

        def __getattr__(self, attribute: str) -> object:
            return getattr(self._entry, attribute)

        def stat(self, *, follow_symlinks: bool = True) -> os.stat_result:
            raise OSError(errno.ENOTCONN, "Transport endpoint is not connected")

    def scan(directory: Path) -> list:
        return [Dead(e) if e.name == name else e for e in real(directory)]

    monkeypatch.setattr(storage, "_scan", scan)


def added(client: TestClient, libraries: Path, path: str) -> int:
    make(libraries, path)
    response = add(client, path)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def listed(client: TestClient) -> list[dict]:
    return client.get("/api/libraries").json()


def snapshot(folder: Path) -> dict[str, tuple[int, bytes]]:
    return {
        str(path.relative_to(folder)): (
            path.stat().st_mtime_ns,
            path.read_bytes() if path.is_file() else b"",
        )
        for path in sorted(folder.rglob("*"))
    }


# The folder picker


def test_picker_lists_only_visible_folders(
    admin_client: TestClient, libraries: Path, tmp_path: Path
) -> None:
    make(libraries, "Manga/Series", "comics", ".hidden", "@eaDir", "#recycle")
    (libraries / "file.cbz").write_bytes(b"x")
    (tmp_path / "secret").mkdir()
    (libraries / "out").symlink_to(tmp_path / "secret")

    assert admin_client.get("/api/folders").json() == {
        "path": "",
        "folders": [{"name": "comics", "path": "comics"}, {"name": "Manga", "path": "Manga"}],
        "mounted": True,
    }
    assert admin_client.get("/api/folders", params={"path": "Manga/"}).json() == {
        "path": "Manga",
        "folders": [{"name": "Series", "path": "Manga/Series"}],
        "mounted": True,
    }


@pytest.mark.parametrize("path", ["..", "/etc", "a/../..", "a\x00b", "out", "not-there"])
def test_picker_refuses_other_paths(
    admin_client: TestClient, libraries: Path, tmp_path: Path, path: str
) -> None:
    (libraries / "out").symlink_to(tmp_path)

    response = admin_client.get("/api/folders", params={"path": path})

    assert response.status_code == 422
    assert str(tmp_path) not in response.text


@pytest.mark.parametrize("exists", [True, False])
def test_nothing_mounted_is_reported(
    admin_client: TestClient, libraries: Path, exists: bool
) -> None:
    (libraries / ".hidden").mkdir()
    (libraries / ".DS_Store").write_bytes(b"")
    if not exists:
        libraries.rename(libraries.with_name("away"))

    response = admin_client.get("/api/folders")

    assert response.status_code == 200
    assert response.json() == {"path": "", "folders": [], "mounted": False}


@pytest.mark.parametrize("beside", [[], ["more"]])
def test_comics_in_the_libraries_folder_itself_are_something_mounted(
    admin_client: TestClient, libraries: Path, beside: list[str]
) -> None:
    make(libraries, *beside)
    (libraries / "Invented 001.cbz").write_bytes(b"x")

    assert admin_client.get("/api/folders").json() == {
        "path": "",
        "folders": [{"name": name, "path": name} for name in beside],
        "mounted": True,
    }


def test_a_dead_mount_is_all_there_is_at_the_top(
    admin_client: TestClient, libraries: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (libraries / "dead").write_bytes(b"")
    dead_mount(monkeypatch, "dead")

    response = admin_client.get("/api/folders")

    assert response.status_code == 200, response.text
    assert response.json() == {"path": "", "folders": [], "mounted": True}


def test_a_dead_mount_at_the_top_stops_no_folder_below_from_opening(
    admin_client: TestClient, libraries: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    make(libraries, "comics/Series")
    # Looked at before the folder that is asked for.
    (libraries / "aaa").write_bytes(b"")
    dead_mount(monkeypatch, "aaa")

    response = admin_client.get("/api/folders", params={"path": "comics"})

    assert response.status_code == 200, response.text
    assert response.json()["folders"] == [{"name": "Series", "path": "comics/Series"}]
    assert response.json()["mounted"] is True


def test_the_libraries_folder_itself_can_be_a_library(
    admin_client: TestClient, libraries: Path
) -> None:
    make(libraries, "more")
    (libraries / "Invented 001.cbz").write_bytes(b"x")

    response = add(admin_client, "", name="Everything")

    assert response.status_code == 201, response.text
    assert response.json()["path"] == ""
    inside = add(admin_client, "more", name="Second")
    assert inside.status_code == 409
    assert inside.json()["detail"] == (
        "That folder overlaps the library “Everything”. Libraries can't share folders."
    )


@needs_permissions
def test_an_unreadable_folder_is_refused_naming_puid_and_pgid(
    admin_client: TestClient, libraries: Path, lock: Callable[[Path, int], None]
) -> None:
    make(libraries, "locked")
    lock(libraries / "locked", 0o000)

    for response in (
        add(admin_client, "locked"),
        admin_client.get("/api/folders", params={"path": "locked"}),
    ):
        assert response.status_code == 422
        assert "PUID" in response.json()["detail"]
        assert "PGID" in response.json()["detail"]
    assert listed(admin_client) == []


# Adding


def test_a_new_library_is_returned_and_listed(admin_client: TestClient, libraries: Path) -> None:
    make(libraries, "Manga")

    response = add(admin_client, "Manga/", name="  My manga ", kind="manga")

    assert response.status_code == 201
    library = response.json()
    assert library == {
        "id": library["id"],
        "name": "My manga",
        "type": "manga",
        "path": "Manga",
        "status": "online",
        "writable": True,
        "writable_reason": None,
        "comic_count": 0,
        "pending_missing": 0,
    }
    assert listed(admin_client) == [library]
    assert list((libraries / "Manga").iterdir()) == []


@pytest.mark.parametrize(
    "body",
    [
        {"path": "not-there"},
        {"path": "a-file"},
        {"path": ".."},
        {"path": "/etc"},
        {"path": "out"},
        {"name": "   "},
        {"name": "x" * 101},
        {"type": "novels"},
    ],
)
def test_a_library_that_cannot_be_used_is_refused(
    admin_client: TestClient, libraries: Path, tmp_path: Path, body: dict[str, str]
) -> None:
    make(libraries, "ok")
    (libraries / "a-file").write_bytes(b"")
    (libraries / "out").symlink_to(tmp_path)

    response = admin_client.post(
        "/api/libraries", json={"name": "n", "type": "comics", "path": "ok"} | body
    )

    assert response.status_code == 422
    assert listed(admin_client) == []
    assert str(tmp_path) not in response.text


@pytest.mark.parametrize(
    "first, second",
    [
        ("a/b", "a"),
        ("a", "a/b"),
        ("a", "a"),
        ("a", "a/"),
        ("a", "link-to-a"),
        ("a/b", "link-to-a"),
        ("", "a"),
        ("a", ""),
    ],
)
def test_overlapping_library_is_refused(
    admin_client: TestClient, libraries: Path, first: str, second: str
) -> None:
    make(libraries, "a/b")
    (libraries / "link-to-a").symlink_to(libraries / "a")
    assert add(admin_client, first).status_code == 201

    response = add(admin_client, second)

    assert response.status_code == 409
    assert "Comics" in response.json()["detail"]
    assert len(listed(admin_client)) == 1


def test_folders_that_only_share_the_start_of_a_name_do_not_overlap(
    admin_client: TestClient, libraries: Path
) -> None:
    added(admin_client, libraries, "a")
    added(admin_client, libraries, "ab")


def test_overlap_ignores_case_where_the_file_system_does(
    admin_client: TestClient, libraries: Path
) -> None:
    make(libraries, "Manga/Series")
    if not (libraries / "manga").exists():
        pytest.skip("this file system tells names apart by case")
    assert add(admin_client, "Manga").status_code == 201

    assert add(admin_client, "manga").status_code == 409
    assert add(admin_client, "MANGA/series").status_code == 409


@pytest.mark.parametrize("name", ["Manga", unicodedata.normalize("NFD", "まんが")])
def test_overlap_with_a_library_that_is_away_is_cautious(
    admin_client: TestClient, libraries: Path, name: str
) -> None:
    added(admin_client, libraries, f"{name}/Series")
    (libraries / name / "Series").rmdir()
    (libraries / name).rmdir()
    # Only the parent comes back, under another spelling: the library itself stays away.
    other = unicodedata.normalize("NFC", name).lower()
    make(libraries, other)

    assert add(admin_client, other).status_code == 409


def test_two_overlapping_libraries_added_at_once_cannot_both_succeed(
    admin_client: TestClient, libraries: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    make(libraries, "a/b")
    both_checked = threading.Barrier(2, timeout=10)
    probe = LocalStorage.probe_write

    def probe_together(storage: LocalStorage) -> WriteAccess:
        both_checked.wait()
        return probe(storage)

    monkeypatch.setattr(LocalStorage, "probe_write", probe_together)

    with ThreadPoolExecutor(2) as pool:
        codes = list(pool.map(lambda path: add(admin_client, path).status_code, ["a", "a/b"]))

    assert sorted(codes) == [201, 409]
    assert len(listed(admin_client)) == 1


def test_the_file_system_is_not_asked_while_the_database_is_locked(
    admin_client: TestClient, libraries: Path, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    added(admin_client, libraries, "a")
    make(libraries, "b")
    locked: list[bool] = []

    def watched(outer: Path, inner: Path) -> bool:
        with engine.connect() as connection:
            connection.exec_driver_sql("PRAGMA busy_timeout=0")
            try:
                connection.exec_driver_sql("BEGIN IMMEDIATE")
                locked.append(False)
            except OperationalError:
                locked.append(True)
            connection.rollback()
            connection.exec_driver_sql("PRAGMA busy_timeout=5000")
        return False

    monkeypatch.setattr("tankobox.infrastructure.library_folders._contains", watched)

    assert add(admin_client, "b").status_code == 201
    assert locked and not any(locked)


def test_a_library_is_stored_as_the_folder_that_was_checked(
    admin_client: TestClient, libraries: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    make(libraries, "a", "b")
    (libraries / "link").symlink_to(libraries / "a")
    probe = LocalStorage.probe_write

    def retarget_first(storage: LocalStorage) -> WriteAccess:
        (libraries / "link").unlink()
        (libraries / "link").symlink_to(libraries / "b")
        return probe(storage)

    monkeypatch.setattr(LocalStorage, "probe_write", retarget_first)

    assert add(admin_client, "link").json()["path"] == "a"


def test_a_recheck_looks_at_where_the_folder_leads_now(
    admin_client: TestClient, libraries: Path, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    make(libraries, "a", "b/inner")
    probe = LocalStorage.probe_write

    def change_meanwhile(storage: LocalStorage) -> WriteAccess:
        access = probe(storage)
        with write_transaction(session_factory(engine)) as session:
            session.add(Library(name="Other", type=LibraryType.COMICS, root_path="b"))
        (libraries / "a").rmdir()
        # Now inside the other library, which the first path's parents don't show.
        (libraries / "a").symlink_to(libraries / "b" / "inner")
        return access

    monkeypatch.setattr(LocalStorage, "probe_write", change_meanwhile)

    assert add(admin_client, "a").status_code == 409


@pytest.mark.parametrize("path", [".hidden", "ok/.hidden/x", "#recycle", "ok/@eaDir", "lost+found"])
def test_a_hidden_or_system_folder_cannot_be_a_library(
    admin_client: TestClient, libraries: Path, path: str
) -> None:
    make(libraries, path)

    response = add(admin_client, path)

    assert response.status_code == 422
    assert "hidden" in response.json()["detail"]
    assert listed(admin_client) == []


def test_a_link_to_a_hidden_folder_cannot_be_a_library(
    admin_client: TestClient, libraries: Path
) -> None:
    make(libraries, ".hid/x")
    (libraries / "vis").symlink_to(libraries / ".hid")

    for path in ("vis", "vis/x"):
        response = add(admin_client, path)
        assert response.status_code == 422
        assert "hidden" in response.json()["detail"]
    assert listed(admin_client) == []


def test_a_link_to_a_folder_whose_name_is_not_utf8_is_refused(
    admin_client: TestClient, libraries: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Faked, as not every file system can hold such a name.
    monkeypatch.setattr(
        "tankobox.infrastructure.library_folders.resolve_inside",
        lambda root, path: root.resolve() / "bad-\udcff",
    )

    response = add(admin_client, "link")

    assert response.status_code == 422
    assert "UTF-8" in response.json()["detail"]


@needs_permissions
def test_read_only_folder_is_accepted_with_reason(
    admin_client: TestClient, libraries: Path, lock: Callable[[Path, int], None]
) -> None:
    make(libraries, "ro")
    lock(libraries / "ro", 0o500)

    response = add(admin_client, "ro")

    assert response.status_code == 201
    assert response.json()["writable"] is False
    assert "PUID" in response.json()["writable_reason"]
    assert listed(admin_client) == [response.json()]


@needs_permissions
def test_asking_for_a_scan_tests_writing_again(
    admin_client: TestClient, libraries: Path, lock: Callable[[Path, int], None]
) -> None:
    make(libraries, "ro")
    lock(libraries / "ro", 0o500)
    library_id = add(admin_client, "ro").json()["id"]
    (libraries / "ro").chmod(0o755)

    assert admin_client.post(f"/api/libraries/{library_id}/scan").status_code == 202

    (library,) = listed(admin_client)
    assert (library["writable"], library["writable_reason"]) == (True, None)


def test_listing_libraries_writes_nothing(
    admin_client: TestClient, libraries: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    added(admin_client, libraries, "a")
    monkeypatch.setattr(LocalStorage, "probe_write", lambda _: pytest.fail("wrote a probe"))

    assert admin_client.get("/api/libraries").status_code == 200


# Scans


def scan_job(queue: JobQueue) -> Job:
    job = queue.claim(Lane.SCAN, "test")
    assert job is not None
    return job


def test_adding_a_library_queues_a_scan(
    admin_client: TestClient, libraries: Path, queue: JobQueue
) -> None:
    library_id = added(admin_client, libraries, "a")

    again = admin_client.post(f"/api/libraries/{library_id}/scan")
    job = scan_job(queue)

    assert again.status_code == 202
    assert again.json() == {"job_id": job.id}
    assert (job.kind, job.payload, job.lane) == ("scan", {"library_id": library_id}, Lane.SCAN)
    assert queue.claim(Lane.SCAN, "test") is None
    # A running scan may already have passed what changed, so another is queued.
    assert admin_client.post(f"/api/libraries/{library_id}/scan").json()["job_id"] != job.id


@pytest.mark.parametrize("method, suffix", [("PATCH", ""), ("DELETE", ""), ("POST", "/scan")])
def test_an_unknown_library_is_not_found(
    admin_client: TestClient, method: str, suffix: str
) -> None:
    response = admin_client.request(method, f"/api/libraries/99{suffix}", json={})

    assert response.status_code == 404
    huge = admin_client.request(method, f"/api/libraries/{2**63}{suffix}", json={})
    assert huge.status_code == 422


# Comics, changing and removing


def add_comic(engine: Engine, library_id: int, path: str, status: FileStatus) -> int:
    with write_transaction(session_factory(engine)) as session:
        comic = Comic(
            library_id=library_id,
            relative_path=path,
            disk_path=path,
            format=ComicFormat.CBZ,
            size=1,
            mtime_ns=1,
            file_status=status,
        )
        session.add(comic)
        session.flush()
        session.execute(
            text("INSERT INTO comic_search (rowid, series) VALUES (:id, 'Saga')"), {"id": comic.id}
        )
        session.execute(
            text("INSERT INTO comic_search_trigram (rowid, text) VALUES (:id, 'saga')"),
            {"id": comic.id},
        )
        return comic.id


def test_comics_that_are_not_missing_are_counted_in_one_query(
    admin_client: TestClient, libraries: Path, engine: Engine, app: FastAPI
) -> None:
    first = added(admin_client, libraries, "a")
    second = added(admin_client, libraries, "b")
    added(admin_client, libraries, "c")
    for library_id, path, status in [
        (first, "1", FileStatus.PRESENT),
        (first, "2", FileStatus.UNREADABLE),
        (first, "3", FileStatus.MISSING),
        (second, "1", FileStatus.PRESENT),
    ]:
        add_comic(engine, library_id, path, status)
    statements: list[str] = []
    event.listen(
        app.state.engine, "before_cursor_execute", lambda *args: statements.append(args[2])
    )

    counts = [library["comic_count"] for library in listed(admin_client)]

    assert counts == [2, 1, 0]
    assert len([statement for statement in statements if "comic" in statement]) == 1


def test_name_and_type_can_be_changed(admin_client: TestClient, libraries: Path) -> None:
    library_id = added(admin_client, libraries, "a")
    url = f"/api/libraries/{library_id}"

    response = admin_client.patch(url, json={"name": " New ", "type": "manga"})

    assert response.status_code == 200
    assert (response.json()["name"], response.json()["type"]) == ("New", "manga")
    assert admin_client.patch(url, json={}).json() == response.json()
    assert listed(admin_client) == [response.json()]


@pytest.mark.parametrize("body", [{"path": "b"}, {"name": ""}, {"type": "novels"}])
def test_nothing_else_can_be_changed(
    admin_client: TestClient, libraries: Path, body: dict[str, str]
) -> None:
    library_id = added(admin_client, libraries, "a")
    before = listed(admin_client)

    assert admin_client.patch(f"/api/libraries/{library_id}", json=body).status_code == 422
    assert listed(admin_client) == before


def test_deleting_a_library_keeps_its_files(
    admin_client: TestClient, libraries: Path, engine: Engine
) -> None:
    library_id = added(admin_client, libraries, "a")
    kept = added(admin_client, libraries, "b")
    (libraries / "a" / "1.cbz").write_bytes(b"comic")
    add_comic(engine, library_id, "1.cbz", FileStatus.PRESENT)
    add_comic(engine, kept, "1.cbz", FileStatus.PRESENT)
    before = snapshot(libraries)

    response = admin_client.delete(f"/api/libraries/{library_id}")

    assert response.status_code == 204
    assert snapshot(libraries) == before
    with session_factory(engine)() as session:
        assert session.scalars(select(Library.id)).all() == [kept]
        assert session.scalar(select(func.count()).select_from(Comic)) == 1
        assert session.scalar(text("SELECT count(*) FROM comic_search")) == 1
        assert session.scalar(text("SELECT count(*) FROM comic_search_trigram")) == 1


def test_deleting_a_library_stops_its_jobs(
    admin_client: TestClient, libraries: Path, engine: Engine, queue: JobQueue
) -> None:
    library_id = added(admin_client, libraries, "a")
    other = added(admin_client, libraries, "b")
    running = scan_job(queue)
    waiting = queue.enqueue("scan", {"library_id": library_id}, Lane.SCAN, f"scan:{library_id}")
    failed = queue.enqueue("later", {"library_id": library_id}, Lane.LONG)
    claimed = queue.claim(Lane.LONG, "test")
    assert claimed is not None and claimed.id == failed
    queue.fail(claimed, "broke")
    unrelated = queue.enqueue("purge", {}, Lane.LONG)
    context = JobContext(queue, running, threading.Event())
    with write_transaction(session_factory(engine)) as session:
        context.raise_if_cancelled_in(SqliteRepositories(session))

    assert admin_client.delete(f"/api/libraries/{library_id}").status_code == 204

    def state(job_id: int) -> JobState:
        job = queue.get(job_id)
        assert job is not None
        return job.state

    assert [state(job) for job in (running.id, waiting, failed)] == [JobState.CANCELLED] * 3
    assert state(unrelated) is JobState.QUEUED
    queue.retry_failed(failed)
    assert state(failed) is JobState.CANCELLED
    # A scan that is running finds out before it writes, even inside its own transaction.
    with pytest.raises(JobStopped), write_transaction(session_factory(engine)) as session:
        context.raise_if_cancelled_in(SqliteRepositories(session))
    with pytest.raises(JobStopped):
        context.raise_if_cancelled()
    remaining = scan_job(queue)
    assert remaining.payload == {"library_id": other}


def test_a_library_added_after_a_removal_gets_an_id_and_scan_of_its_own(
    admin_client: TestClient, libraries: Path, queue: JobQueue
) -> None:
    library_id = added(admin_client, libraries, "a")
    old = scan_job(queue)
    admin_client.delete(f"/api/libraries/{library_id}")
    assert scan_job(queue).kind == "tidy_covers"

    new_id = added(admin_client, libraries, "b")

    assert new_id > library_id
    new = scan_job(queue)
    assert new.id != old.id
    assert new.payload == {"library_id": new_id}


def test_confirming_missing_comics_queues_a_scan(
    admin_client: TestClient, libraries: Path, engine: Engine, queue: JobQueue
) -> None:
    library_id = added(admin_client, libraries, "a")
    queue.cancel(scan_job(queue).id)
    url = f"/api/libraries/{library_id}/confirm-missing"
    assert admin_client.post(url).status_code == 409
    with write_transaction(session_factory(engine)) as session:
        library = session.get_one(Library, library_id)
        library.pending_missing, library.waiting_ids = 2, [4, 7]
    assert listed(admin_client)[0]["pending_missing"] == 2

    response = admin_client.post(url)

    assert response.status_code == 202
    job = scan_job(queue)
    assert response.json() == {"job_id": job.id}
    assert (job.kind, job.payload) == ("scan", {"library_id": library_id})
    with session_factory(engine)() as session:
        assert session.get_one(Library, library_id).approved_ids == [4, 7]


def test_confirming_an_unknown_library_is_not_found(admin_client: TestClient) -> None:
    assert admin_client.post("/api/libraries/99/confirm-missing").status_code == 404
