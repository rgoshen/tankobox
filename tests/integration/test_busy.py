"""Every route says it can be tried again when the database is locked by another writer."""

import sqlite3
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event

from tankobox.config import Settings
from tankobox.infrastructure.db import upgrade
from tankobox.web.app import create_app


@pytest.fixture
def client(engine: Engine, tmp_path: Path) -> Iterator[TestClient]:
    upgrade(engine)
    settings = Settings(config_dir=tmp_path, libraries_dir=tmp_path / "libraries")
    app = create_app(settings)

    def impatient(connection: Any, record: Any) -> None:
        connection.execute("PRAGMA busy_timeout=20")

    event.listen(app.state.engine, "connect", impatient)
    auth = app.state.auth
    token = auth.create_admin(auth.issue_setup_code(), "admin", "correct horse battery")
    with TestClient(app, headers={"X-Tankobox": "1"}) as client:
        client.cookies.set("tankobox_session", token)
        app.state.engine.dispose()
        yield client


@pytest.mark.parametrize(
    "method, url, body",
    [
        ("PUT", "/api/comics/1/progress", {"page": 1}),
        ("DELETE", "/api/comics/1", None),
        ("POST", "/api/jobs/1/cancel", None),
        ("DELETE", "/api/libraries/1", None),
        ("POST", "/api/libraries/1/confirm-missing", None),
        ("POST", "/api/login", {"username": "admin", "password": "correct horse battery"}),
    ],
)
def test_a_locked_database_is_a_503_to_try_again(
    client: TestClient,
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
    method: str,
    url: str,
    body: object,
) -> None:
    other = sqlite3.connect(tmp_path / "tankobox.db")
    other.execute("BEGIN IMMEDIATE")
    try:
        response = client.request(method, url, json=body)
    finally:
        other.rollback()
        other.close()

    assert response.status_code == 503, response.text
    assert response.json()["code"] == "database_busy"
    assert response.headers["retry-after"] == "1"
    assert not [r for r in caplog.records if r.levelname == "ERROR"]


def test_any_other_database_fault_is_still_a_500(
    client: TestClient, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    other = sqlite3.connect(tmp_path / "tankobox.db")
    other.execute("DROP TABLE reading_progress")
    other.commit()
    other.close()

    response = client.get("/api/comics")

    assert response.status_code == 500
    assert "a request failed" in [r.message for r in caplog.records]


def test_every_api_operation_says_it_can_be_busy(tmp_path: Path) -> None:
    schema = create_app(Settings(config_dir=tmp_path)).openapi()

    operations = {
        (method, path): operation
        for path, methods in schema["paths"].items()
        for method, operation in methods.items()
    }
    for key, operation in operations.items():
        assert "503" in operation["responses"], key
    answer = operations["get", "/api/libraries"]["responses"]["503"]
    assert answer["content"]["application/json"]["schema"]["$ref"].endswith("/CodedErrorResponse")
