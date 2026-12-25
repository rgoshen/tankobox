"""Serving the built web app beside the API."""

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine

from tankobox.config import Settings
from tankobox.infrastructure.db import upgrade
from tankobox.web.app import create_app

PAGE = "<!doctype html><title>Tankobox</title>"
BROWSER = {"Accept": "text/html,application/xhtml+xml,*/*;q=0.8"}


def build(folder: Path) -> Path:
    (folder / "assets").mkdir(parents=True)
    (folder / "index.html").write_text(PAGE)
    (folder / "assets" / "index-abc123.js").write_text("export {}")
    return folder


@pytest.fixture
def web(engine: Engine, tmp_path: Path) -> Iterator[TestClient]:
    upgrade(engine)
    settings = Settings(config_dir=tmp_path, web_dir=build(tmp_path / "dist"))
    with TestClient(create_app(settings), headers={"X-Tankobox": "1"}) as client:
        yield client


def signed_in(client: TestClient) -> TestClient:
    service = client.app.state.auth  # type: ignore[attr-defined]
    code = service.issue_setup_code()
    body = {"code": code, "username": "sam", "password": "correct horse battery"}
    assert client.post("/api/setup", json=body).status_code == 201
    return client


@pytest.mark.parametrize("path", ["/", "/login", "/add", "/comic/3"])
def test_a_page_or_deep_link_gets_the_app_without_login(web: TestClient, path: str) -> None:
    response = web.get(path, headers=BROWSER)

    assert response.status_code == 200
    assert response.text == PAGE
    assert response.headers["cache-control"] == "no-cache"
    assert "default-src 'self'" in response.headers["content-security-policy"]
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"


def test_a_hashed_asset_is_kept_for_a_year(web: TestClient) -> None:
    response = web.get("/assets/index-abc123.js")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert "default-src 'self'" in response.headers["content-security-policy"]
    again = web.get("/assets/index-abc123.js", headers={"If-None-Match": response.headers["etag"]})
    assert again.status_code == 304
    assert again.headers["cache-control"] == "public, max-age=31536000, immutable"


@pytest.mark.parametrize("headers", [{}, BROWSER], ids=["script", "browser"])
@pytest.mark.parametrize("path", ["/assets/index-gone.js", "/assets/gone/", "/assets/"])
def test_a_missing_asset_is_not_the_app_and_is_not_kept(
    web: TestClient, path: str, headers: dict[str, str]
) -> None:
    response = web.get(path, headers=headers)

    assert response.status_code == 404
    assert response.text != PAGE
    assert response.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("path", ["/api/nothing-here", "/api", "/api/comics/x/y"])
def test_an_unknown_api_path_stays_a_json_404_for_a_browser(web: TestClient, path: str) -> None:
    assert web.get(path, headers=BROWSER).status_code == 401

    response = signed_in(web).get(path, headers=BROWSER)

    assert response.status_code == 404
    assert response.json() == {"detail": "Not Found"}
    assert response.headers["cache-control"] == "no-store"


def test_nothing_outside_the_build_is_served(web: TestClient, tmp_path: Path) -> None:
    (tmp_path / "secret.txt").write_text("secret")

    for path in ("/%2e%2e/secret.txt", "/assets/%2e%2e/%2e%2e/secret.txt"):
        assert "secret" not in web.get(path).text


def test_without_a_build_the_server_starts_and_says_so(
    engine: Engine, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    upgrade(engine)
    settings = Settings(config_dir=tmp_path, web_dir=tmp_path / "absent")

    with TestClient(create_app(settings)) as client:
        assert client.get("/", headers=BROWSER).status_code == 404
        assert client.get("/api/setup").status_code == 200

    (warning,) = [r for r in caplog.records if r.levelname == "WARNING"]
    assert "pnpm --dir web build" in warning.getMessage()
    assert str(tmp_path / "absent") in warning.getMessage()


def test_the_build_is_looked_for_beside_the_source() -> None:
    assert Settings().web_dir == Path(__file__).parents[2] / "web" / "dist"
