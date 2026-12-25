"""A full disk is said to be one, on every route that has to write."""

import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine
from sqlalchemy.exc import OperationalError

from tankobox.config import Settings
from tankobox.infrastructure import unit_of_work
from tankobox.infrastructure.db import upgrade
from tankobox.web.app import create_app

PASSWORD = "correct horse battery"


@pytest.fixture
def client(engine: Engine, tmp_path: Path) -> Iterator[TestClient]:
    upgrade(engine)
    (tmp_path / "libraries" / "comics").mkdir(parents=True)
    app = create_app(Settings(config_dir=tmp_path, libraries_dir=tmp_path / "libraries"))
    auth = app.state.auth
    token = auth.create_admin(auth.issue_setup_code(), "admin", PASSWORD)
    with TestClient(app, headers={"X-Tankobox": "1"}) as client:
        client.cookies.set("tankobox_session", token)
        app.state.libraries.add("Shelf", "comics", "comics")
        yield client


def fill_the_disk(monkeypatch: pytest.MonkeyPatch) -> None:
    def full(*args: Any) -> Any:
        raise OperationalError("", {}, sqlite3.OperationalError("database or disk is full"))

    monkeypatch.setattr(unit_of_work, "write_transaction", full)


@pytest.mark.parametrize(
    "method, url, body",
    [
        ("PUT", "/api/comics/1/progress", {"page": 1}),
        ("POST", "/api/login", {"username": "admin", "password": PASSWORD}),
        ("POST", "/api/libraries/1/scan", None),
    ],
    ids=["progress", "sign-in", "scan"],
)
def test_a_full_disk_is_a_507_that_says_so(
    client: TestClient,
    monkeypatch: pytest.MonkeyPatch,
    method: str,
    url: str,
    body: object,
) -> None:
    fill_the_disk(monkeypatch)

    response = client.request(method, url, json=body)

    assert response.status_code == 507
    assert response.json() == {
        "detail": "The disk holding Tankobox's settings is full.",
        "code": "disk_full",
    }
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize(
    "method, path",
    [
        ("put", "/api/comics/{comic_id}/progress"),
        ("post", "/api/login"),
        ("post", "/api/libraries/{library_id}/scan"),
    ],
)
def test_the_answer_is_in_the_schema(client: TestClient, method: str, path: str) -> None:
    app: Any = client.app

    answers = app.openapi()["paths"][path][method]["responses"]

    assert answers["507"]["content"]["application/json"]["schema"]["$ref"].endswith(
        "CodedErrorResponse"
    )
