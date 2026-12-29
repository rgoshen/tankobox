"""The folder-change routes: what a check answers, and what the switch may do."""

import shutil
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select

from tankobox.config import Settings
from tankobox.domain.comic import ComicFormat, LibraryType
from tankobox.infrastructure.db import session_factory, upgrade
from tankobox.infrastructure.tables import Comic, Job, Library
from tankobox.web.app import create_app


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


def add(client: TestClient, path: str, name: str = "Comics") -> int:
    response = client.post("/api/libraries", json={"name": name, "type": "comics", "path": path})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def make(libraries: Path, folder: str, *files: str) -> None:
    """A folder under the libraries folder, holding one-byte files."""
    target = libraries / folder
    target.mkdir(parents=True, exist_ok=True)
    for file in files:
        (target / file).write_bytes(b"x")


def comics(engine: Engine, library_id: int, *names: str) -> None:
    with session_factory(engine).begin() as session:
        for name in names:
            session.add(
                Comic(
                    library_id=library_id,
                    relative_path=name,
                    disk_path=name,
                    format=ComicFormat.CBZ,
                    size=1,
                    mtime_ns=1,
                )
            )


def test_a_check_answers_what_it_found(
    admin_client: TestClient, engine: Engine, libraries: Path
) -> None:
    make(libraries, "comics")
    library_id = add(admin_client, "comics")
    comics(engine, library_id, "a.cbz", "b.cbz")
    make(libraries, "moved", "a.cbz", "b.cbz")

    response = admin_client.post(
        f"/api/libraries/{library_id}/folder-check", json={"path": "moved"}
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["id"] >= 1
    assert body["path"] == "moved"
    assert (body["total"], body["found"], body["missing"], body["new_files"]) == (2, 2, 0, 0)
    assert body["usable"] is True


def test_the_current_check_is_answered_or_null(
    admin_client: TestClient, engine: Engine, libraries: Path
) -> None:
    make(libraries, "comics")
    library_id = add(admin_client, "comics")
    comics(engine, library_id, "a.cbz")
    make(libraries, "moved", "a.cbz")

    assert admin_client.get(f"/api/libraries/{library_id}/folder-check").json() is None

    made = admin_client.post(f"/api/libraries/{library_id}/folder-check", json={"path": "moved"})
    assert made.status_code == 201, made.text
    assert admin_client.get(f"/api/libraries/{library_id}/folder-check").json() == made.json()


def test_using_the_folder_switches_and_spends_the_check(
    admin_client: TestClient, engine: Engine, libraries: Path
) -> None:
    make(libraries, "comics")
    library_id = add(admin_client, "comics")
    comics(engine, library_id, "a.cbz")
    make(libraries, "moved", "a.cbz")
    made = admin_client.post(f"/api/libraries/{library_id}/folder-check", json={"path": "moved"})
    assert made.status_code == 201, made.text

    switched = admin_client.put(
        f"/api/libraries/{library_id}/folder", json={"check_id": made.json()["id"]}
    )

    assert switched.status_code == 200, switched.text
    # The answer carries the scan the switch queued, so the card can announce it.
    job_id = switched.json()["job_id"]
    assert isinstance(job_id, int)
    with session_factory(engine)() as session:
        job = session.get_one(Job, job_id)
        assert job.kind == "scan"
        assert job.payload.get("library_id") == library_id
    listed = admin_client.get("/api/libraries").json()
    assert [lib["path"] for lib in listed if lib["id"] == library_id] == ["moved"]
    assert admin_client.get(f"/api/libraries/{library_id}/folder-check").json() is None


def test_an_older_check_is_outdated_when_the_newer_folders_folder_is_gone(
    admin_client: TestClient, engine: Engine, libraries: Path
) -> None:
    make(libraries, "comics")
    library_id = add(admin_client, "comics")
    comics(engine, library_id, "a.cbz")
    make(libraries, "moved", "a.cbz")
    older = admin_client.post(f"/api/libraries/{library_id}/folder-check", json={"path": "moved"})
    assert older.status_code == 201, older.text
    make(libraries, "temp", "a.cbz")
    newer = admin_client.post(f"/api/libraries/{library_id}/folder-check", json={"path": "temp"})
    assert newer.status_code == 201, newer.text
    shutil.rmtree(libraries / "temp")

    response = admin_client.put(
        f"/api/libraries/{library_id}/folder", json={"check_id": older.json()["id"]}
    )

    # The newer check's folder has gone: the answer is the older check being
    # outdated, not a refusal about that folder.
    assert response.status_code == 409
    assert response.json()["code"] == "check_outdated"


def test_the_folder_routes_describe_a_code_only_where_one_comes(app: FastAPI) -> None:
    schema = app.openapi()
    check = schema["paths"]["/api/libraries/{library_id}/folder-check"]
    folder = schema["paths"]["/api/libraries/{library_id}/folder"]
    # A body too large is a refusal these routes can answer.
    assert "413" in check["post"]["responses"]
    assert "413" in folder["put"]["responses"]
    # But most refusals carry only the server's words, so the code is not required.
    model = schema["components"]["schemas"]["MaybeCodedErrorResponse"]
    assert "code" not in model["required"]


def test_routes_need_a_login(app: FastAPI) -> None:
    with TestClient(app, headers={"X-Tankobox": "1"}) as client:
        assert client.post("/api/libraries/1/folder-check", json={"path": "x"}).status_code == 401
        assert client.get("/api/libraries/1/folder-check").status_code == 401
        assert (
            client.post(
                "/api/libraries/1/folder-check/look-inside", json={"check_id": 1}
            ).status_code
            == 401
        )
        assert client.put("/api/libraries/1/folder", json={"check_id": 1}).status_code == 401


def test_changing_routes_need_the_header(app: FastAPI, engine: Engine) -> None:
    with session_factory(engine).begin() as session:
        session.add(Library(id=1, name="Comics", type=LibraryType.COMICS, root_path="comics"))
    with TestClient(app) as client:
        auth = app.state.auth
        token = auth.create_admin(auth.issue_setup_code(), "admin", "correct horse battery")
        client.cookies.set("tankobox_session", token)
        assert client.post("/api/libraries/1/folder-check", json={"path": "x"}).status_code == 403
        assert (
            client.post(
                "/api/libraries/1/folder-check/look-inside", json={"check_id": 1}
            ).status_code
            == 403
        )
        assert client.put("/api/libraries/1/folder", json={"check_id": 1}).status_code == 403
        assert client.get("/api/libraries/1/folder-check").status_code == 200


def test_a_library_that_is_not_there_is_not_found(admin_client: TestClient) -> None:
    assert (
        admin_client.post("/api/libraries/999/folder-check", json={"path": "x"}).status_code == 404
    )
    assert admin_client.get("/api/libraries/999/folder-check").status_code == 404
    assert admin_client.put("/api/libraries/999/folder", json={"check_id": 1}).status_code == 404


def test_a_library_that_changed_makes_the_check_outdated(
    admin_client: TestClient, engine: Engine, libraries: Path
) -> None:
    make(libraries, "comics")
    library_id = add(admin_client, "comics")
    comics(engine, library_id, "a.cbz")
    make(libraries, "moved", "a.cbz")
    made = admin_client.post(f"/api/libraries/{library_id}/folder-check", json={"path": "moved"})
    assert made.status_code == 201, made.text
    comics(engine, library_id, "b.cbz")

    response = admin_client.put(
        f"/api/libraries/{library_id}/folder", json={"check_id": made.json()["id"]}
    )

    assert response.status_code == 409
    assert response.json()["code"] == "check_outdated"


def test_an_older_check_is_outdated(
    admin_client: TestClient, engine: Engine, libraries: Path
) -> None:
    make(libraries, "comics")
    library_id = add(admin_client, "comics")
    comics(engine, library_id, "a.cbz")
    make(libraries, "moved", "a.cbz")
    old = admin_client.post(f"/api/libraries/{library_id}/folder-check", json={"path": "moved"})
    newer = admin_client.post(f"/api/libraries/{library_id}/folder-check", json={"path": "moved"})
    assert newer.status_code == 201, newer.text

    response = admin_client.put(
        f"/api/libraries/{library_id}/folder", json={"check_id": old.json()["id"]}
    )

    assert response.status_code == 409
    assert response.json()["code"] == "check_outdated"


def test_a_folder_with_none_of_the_comics_is_refused(
    admin_client: TestClient, engine: Engine, libraries: Path
) -> None:
    make(libraries, "comics")
    library_id = add(admin_client, "comics")
    comics(engine, library_id, "a.cbz")
    make(libraries, "wrong", "other.cbz")
    made = admin_client.post(f"/api/libraries/{library_id}/folder-check", json={"path": "wrong"})
    assert made.status_code == 201, made.text
    assert made.json()["usable"] is False

    response = admin_client.put(
        f"/api/libraries/{library_id}/folder", json={"check_id": made.json()["id"]}
    )

    assert response.status_code == 409
    assert response.json()["code"] == "nothing_found"


def test_another_librarys_folder_is_refused(
    admin_client: TestClient, engine: Engine, libraries: Path
) -> None:
    make(libraries, "comics")
    make(libraries, "other")
    make(libraries, "free")
    first = add(admin_client, "comics")
    add(admin_client, "other", "Other")
    comics(engine, first, "a.cbz")

    refused = admin_client.post(f"/api/libraries/{first}/folder-check", json={"path": "other"})
    assert refused.status_code == 409

    made = admin_client.post(f"/api/libraries/{first}/folder-check", json={"path": "free"})
    assert made.status_code == 201, made.text
    # The folder is taken by another library after the check was made.
    add(admin_client, "free", "Later")

    response = admin_client.put(
        f"/api/libraries/{first}/folder", json={"check_id": made.json()["id"]}
    )

    assert response.status_code == 409


def test_a_path_outside_the_libraries_folder_is_refused(
    admin_client: TestClient, libraries: Path
) -> None:
    make(libraries, "comics")
    library_id = add(admin_client, "comics")

    response = admin_client.post(
        f"/api/libraries/{library_id}/folder-check", json={"path": "../elsewhere"}
    )

    assert response.status_code == 422
    assert "libraries folder" in response.json()["detail"]


def test_patch_still_refuses_a_path(admin_client: TestClient, libraries: Path) -> None:
    make(libraries, "comics")
    library_id = add(admin_client, "comics")

    response = admin_client.patch(f"/api/libraries/{library_id}", json={"path": "moved"})

    assert response.status_code == 422


def look_inside_made(
    admin_client: TestClient, engine: Engine, libraries: Path, check_id: int, library_id: int
) -> dict:
    response = admin_client.post(
        f"/api/libraries/{library_id}/folder-check/look-inside", json={"check_id": check_id}
    )
    assert response.status_code == 202, response.text
    return response.json()


def test_looking_inside_is_queued_and_answers_where_it_is(
    admin_client: TestClient, engine: Engine, libraries: Path
) -> None:
    make(libraries, "comics")
    library_id = add(admin_client, "comics")
    comics(engine, library_id, "a.cbz")
    make(libraries, "moved", "a.cbz")
    made = admin_client.post(f"/api/libraries/{library_id}/folder-check", json={"path": "moved"})
    assert made.status_code == 201, made.text
    check_id = made.json()["id"]

    body = look_inside_made(admin_client, engine, libraries, check_id, library_id)

    assert body["looking"] == "running"
    assert (body["looked_at"], body["to_look_at"]) == (0, 0)
    with session_factory(engine)() as session:
        job = session.scalar(select(Job).where(Job.kind == "look_inside"))
    assert job is not None
    assert job.lane == "long"
    assert job.state == "queued"
    assert job.dedupe_key == f"look_inside:{check_id}"
    assert job.payload["library_id"] == library_id
    assert job.payload["check_id"] == check_id
    # The check itself is unchanged but for where the look is.
    shown = admin_client.get(f"/api/libraries/{library_id}/folder-check").json()
    assert shown["looking"] == "running"
    assert (shown["found"], shown["missing"], shown["new_files"]) == (1, 0, 0)


def test_looking_inside_is_not_queued_twice_while_it_runs(
    admin_client: TestClient, engine: Engine, libraries: Path
) -> None:
    make(libraries, "comics")
    library_id = add(admin_client, "comics")
    comics(engine, library_id, "a.cbz")
    make(libraries, "moved", "a.cbz")
    made = admin_client.post(f"/api/libraries/{library_id}/folder-check", json={"path": "moved"})
    assert made.status_code == 201, made.text
    check_id = made.json()["id"]

    look_inside_made(admin_client, engine, libraries, check_id, library_id)
    again = look_inside_made(admin_client, engine, libraries, check_id, library_id)

    assert again["looking"] == "running"
    with session_factory(engine)() as session:
        jobs = session.scalars(select(Job).where(Job.kind == "look_inside")).all()
    assert len(jobs) == 1


def test_looking_inside_needs_a_library_and_its_check(
    admin_client: TestClient, libraries: Path
) -> None:
    away = admin_client.post("/api/libraries/999/folder-check/look-inside", json={"check_id": 1})
    assert away.status_code == 404

    make(libraries, "comics")
    library_id = add(admin_client, "comics")
    # A library with no check at all.
    assert (
        admin_client.post(
            f"/api/libraries/{library_id}/folder-check/look-inside", json={"check_id": 1}
        ).status_code
        == 409
    )

    make(libraries, "moved", "a.cbz")
    made = admin_client.post(f"/api/libraries/{library_id}/folder-check", json={"path": "moved"})
    assert made.status_code == 201, made.text
    newer = admin_client.post(f"/api/libraries/{library_id}/folder-check", json={"path": "moved"})
    assert newer.status_code == 201, newer.text

    # An older check's id is refused, with the code the web app translates.
    response = admin_client.post(
        f"/api/libraries/{library_id}/folder-check/look-inside",
        json={"check_id": made.json()["id"]},
    )
    assert response.status_code == 409
    assert response.json()["code"] == "check_outdated"
