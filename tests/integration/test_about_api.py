"""Which version is running."""

import tomllib
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from tankobox.config import Settings
from tankobox.infrastructure.db import upgrade
from tankobox.web.app import create_app

PYPROJECT = Path(__file__).parents[2] / "pyproject.toml"


@pytest.fixture
def app(engine: Engine, tmp_path: Path) -> FastAPI:
    upgrade(engine)
    return create_app(Settings(config_dir=tmp_path))


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app) as client:
        yield client


def test_a_signed_in_admin_is_told_the_version(app: FastAPI, client: TestClient) -> None:
    auth = app.state.auth
    token = auth.create_admin(auth.issue_setup_code(), "admin", "correct horse battery")
    client.cookies.set("tankobox_session", token)

    answer = client.get("/api/about")

    released = tomllib.loads(PYPROJECT.read_text())["project"]["version"]
    assert (answer.status_code, answer.json()) == (200, {"version": released})


def test_a_visitor_is_not_told_the_version(client: TestClient) -> None:
    answer = client.get("/api/about")

    assert answer.status_code == 401
    assert "version" not in answer.json()
