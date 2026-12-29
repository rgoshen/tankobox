import json
import logging
import os
import re
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import AbstractContextManager
from datetime import UTC, datetime, timedelta
from pathlib import Path

import argon2
import httpx2
import pytest
from fastapi import Body, FastAPI, Request, Response, WebSocket
from fastapi.routing import iter_route_contexts
from fastapi.testclient import TestClient
from sqlalchemy import Engine, delete, event, func, select, text, update
from sqlalchemy.engine.interfaces import DBAPIConnection
from starlette.routing import Mount
from starlette.websockets import WebSocketDisconnect

from tankobox.application.jobs import JobQueue
from tankobox.config import Settings
from tankobox.infrastructure.db import session_factory, upgrade, write_transaction
from tankobox.infrastructure.job_repository import HEARTBEAT_KEY
from tankobox.infrastructure.tables import Admin, LoginSession, Setting
from tankobox.infrastructure.unit_of_work import SqliteRepositories, SqliteUnitOfWork
from tankobox.web import openapi
from tankobox.web.app import create_app
from tankobox.web.deps import allow_body

PASSWORD = "correct horse battery"
ADDRESS = "203.0.113.5"
PROXY = "10.0.0.1"
HEADER = {"X-Tankobox": "1"}
PUBLIC = {
    ("GET", "/api/setup"),
    ("POST", "/api/setup"),
    ("POST", "/api/login"),
    ("GET", "/api/health"),
    ("HEAD", "/api/health"),
}


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    # With a built web app to serve, so that the tests here cover the server as it runs.
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<!doctype html>")
    return Settings(config_dir=tmp_path, trusted_proxies=[PROXY, "172.16.0.0/12"], web_dir=web)


@pytest.fixture
def app(engine: Engine, settings: Settings) -> FastAPI:
    # ``engine`` and ``settings`` share the database file in ``tmp_path``.
    upgrade(engine)
    return create_app(settings)


def make_client(app: FastAPI, address: str = ADDRESS) -> TestClient:
    return TestClient(app, client=(address, 50000), headers=HEADER)


@pytest.fixture
def client(app: FastAPI, caplog: pytest.LogCaptureFixture) -> Iterator[TestClient]:
    caplog.set_level(logging.INFO)
    with make_client(app) as client:
        yield client


def logged_codes(records: list[logging.LogRecord]) -> list[str]:
    found = (re.search(r"Setup code: (\w+)", record.getMessage()) for record in records)
    return [match[1] for match in found if match]


@pytest.fixture
def setup_code(client: TestClient, caplog: pytest.LogCaptureFixture) -> str:
    (code,) = logged_codes(caplog.get_records("setup"))
    return code


def create_admin(client: TestClient, code: str, **changes: str) -> httpx2.Response:
    body = {"code": code, "username": "rick", "password": PASSWORD} | changes
    return client.post("/api/setup", json=body)


def log_in(
    client: TestClient,
    password: str = PASSWORD,
    username: str = "rick",
    headers: dict[str, str] | None = None,
) -> httpx2.Response:
    return client.post(
        "/api/login", json={"username": username, "password": password}, headers=headers
    )


@pytest.fixture
def admin(client: TestClient, setup_code: str) -> str:
    assert create_admin(client, setup_code).status_code == 201
    client.cookies.clear()
    return "rick"


@pytest.fixture
def admin_client(client: TestClient, admin: str) -> TestClient:
    assert log_in(client).status_code == 200
    return client


def sessions_stored(engine: Engine) -> list[LoginSession]:
    with session_factory(engine)() as session:
        return list(session.scalars(select(LoginSession)))


def set_expiry(engine: Engine, expires_at: datetime) -> None:
    with write_transaction(session_factory(engine)) as session:
        session.execute(update(LoginSession).values(expires_at=expires_at))


# Setup


def test_setup_needs_the_right_code(client: TestClient, setup_code: str) -> None:
    assert client.get("/api/setup").json() == {"needed": True}
    wrong = create_admin(client, "22222222" if setup_code != "22222222" else "33333333")
    assert wrong.status_code == 403
    assert "tankobox_session" not in client.cookies

    right = create_admin(client, f" {setup_code.lower()} ")

    assert right.status_code == 201
    assert right.json() == {"username": "rick"}
    assert client.get("/api/me").json() == {"username": "rick"}
    assert client.get("/api/setup").json() == {"needed": False}


def test_setup_works_only_once(client: TestClient, setup_code: str, admin: str) -> None:
    response = create_admin(client, setup_code, username="someone")

    assert response.status_code == 409
    assert "already" in response.json()["detail"]


def test_the_setup_code_is_easy_to_type_and_stored_only_as_a_hash(
    setup_code: str, engine: Engine
) -> None:
    assert re.fullmatch(r"[ABCDEFGHJKMNPQRSTUVWXYZ23456789]{8}", setup_code)
    with session_factory(engine)() as session:
        stored = [row.value for row in session.scalars(select(Setting))]
    assert stored
    assert setup_code not in " ".join(stored)


def test_each_start_replaces_the_setup_code(
    app: FastAPI, settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    with make_client(app):
        pass
    with make_client(create_app(settings)) as client:
        first, second = logged_codes(caplog.records)
        assert first != second
        assert create_admin(client, first).status_code == 403
        assert create_admin(client, second).status_code == 201


def test_no_setup_code_once_there_is_an_admin(
    admin: str, settings: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.clear()
    with make_client(create_app(settings)):
        pass
    assert logged_codes(caplog.records) == []


@pytest.mark.parametrize(
    "changes",
    [
        {"password": "elevenchars"},
        {"password": "x" * 1025},
        {"username": "   "},
        {"username": "x" * 65},
        {"password": "\ud800" * 12},
    ],
)
def test_setup_refuses_bad_names_and_passwords(
    client: TestClient, setup_code: str, changes: dict[str, str]
) -> None:
    body = {"code": setup_code, "username": "rick", "password": PASSWORD} | changes

    # Encoded here because the client can't send a lone surrogate by itself.
    response = client.post(
        "/api/setup", content=json.dumps(body), headers={"Content-Type": "application/json"}
    )

    assert response.status_code == 422
    assert set(response.json()) == {"detail"}
    assert changes.get("password", PASSWORD) not in response.text
    assert client.get("/api/setup").json() == {"needed": True}


def test_twelve_characters_are_enough(client: TestClient, setup_code: str) -> None:
    assert create_admin(client, setup_code, password="twelve chars").status_code == 201


def test_two_setups_at_once_create_one_admin(
    client: TestClient, setup_code: str, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    both_hashing = threading.Barrier(2, timeout=10)
    real_hash = argon2.PasswordHasher.hash

    def hash_together(self: argon2.PasswordHasher, password: str) -> str:
        both_hashing.wait()
        return real_hash(self, password)

    monkeypatch.setattr(argon2.PasswordHasher, "hash", hash_together)

    with ThreadPoolExecutor(2) as pool:
        responses = list(
            pool.map(lambda name: create_admin(client, setup_code, username=name), ["a", "b"])
        )

    assert sorted(response.status_code for response in responses) == [201, 409]
    with session_factory(engine)() as session:
        assert session.scalar(select(func.count()).select_from(Admin)) == 1
    assert len(sessions_stored(engine)) == 1


def test_a_code_replaced_while_the_password_is_hashed_is_refused(
    client: TestClient, setup_code: str, app: FastAPI, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_hash = argon2.PasswordHasher.hash

    def restart_meanwhile(self: argon2.PasswordHasher, password: str) -> str:
        app.state.auth.issue_setup_code()
        return real_hash(self, password)

    monkeypatch.setattr(argon2.PasswordHasher, "hash", restart_meanwhile)

    assert create_admin(client, setup_code).status_code == 403
    assert client.get("/api/setup").json() == {"needed": True}


def test_wrong_codes_are_limited_like_failed_logins(client: TestClient, setup_code: str) -> None:
    wrong = "22222222" if setup_code != "22222222" else "33333333"
    assert [create_admin(client, wrong).status_code for _ in range(5)] == [403] * 5

    blocked = create_admin(client, setup_code)

    assert blocked.status_code == 429
    assert int(blocked.headers["Retry-After"]) > 0


# Protection


def api_routes(app: FastAPI) -> Iterator[tuple[str, str]]:
    """Every method and path the application answers, mounted applications included."""

    def walk(routes: list, prefix: str) -> Iterator[tuple[str, str]]:
        for route in iter_route_contexts(routes):
            path = prefix + (route.path or "")
            if isinstance(route.original_route, Mount):
                inner = list(route.original_route.routes)
                yield from walk(inner, path) if inner else [("GET", path + "/anything")]
                continue
            for method in route.methods or {"GET"}:
                yield method, re.sub(r"{[^}]*}", "1", path)

    yield from walk(app.routes, "")


def test_every_other_route_needs_login(client: TestClient, app: FastAPI) -> None:
    # Routes added without saying anything about protection, as a later task might.
    mounted = FastAPI()
    mounted.get("/secret")(lambda: "secret")
    app.get("/api/added-later")(lambda: "secret")
    app.mount("/api/mounted", mounted)
    app.mount("/api/opaque", FastAPI().router.default)

    routes = set(api_routes(app))

    assert {("GET", "/api/me"), ("POST", "/api/logout")} <= routes
    assert {("GET", "/api/added-later"), ("GET", "/api/mounted/secret")} <= routes
    assert routes >= PUBLIC
    # A browser navigating there gets the same refusal, not the web app.
    browser = {"Accept": "text/html"}
    for method, path in routes - PUBLIC:
        assert path.startswith("/api/"), f"{path} is outside /api"
        assert client.request(method, path).status_code == 401, (method, path)
        assert client.request(method, path, headers=browser).status_code == 401, (method, path)


@pytest.mark.parametrize("path", ["/api/me", "/api/nothing-here", "/api/health/", "/api"])
def test_nothing_under_api_is_revealed_without_login(client: TestClient, path: str) -> None:
    client.cookies.set("tankobox_session", "made-up")
    assert client.get(path, follow_redirects=False).status_code == 401


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"])
def test_the_api_description_is_not_served(client: TestClient, path: str) -> None:
    assert client.get(path).status_code == 404


def test_the_api_description_is_available_to_code(settings: Settings) -> None:
    schema = create_app(settings).openapi()

    operations = {
        operation["operationId"] for path in schema["paths"].values() for operation in path.values()
    }
    assert operations == {
        "get_setup_status",
        "create_admin",
        "log_in",
        "log_out",
        "get_me",
        "get_health",
        "get_about",
        "confirm_missing",
        "list_folders",
        "list_latest_scans",
        "list_libraries",
        "add_library",
        "update_library",
        "delete_library",
        "scan_library",
        "check_folder",
        "current_check",
        "look_inside",
        "use_folder",
        "get_cover",
        "list_pages",
        "get_page",
        "list_comics",
        "list_series",
        "get_comic",
        "set_progress",
        "remove_comic",
        "list_jobs",
        "cancel_job",
        "retry_job",
        "get_events",
    }
    assert "ErrorResponse" in schema["components"]["schemas"]
    assert "HTTPValidationError" not in schema["components"]["schemas"]
    assert not settings.database_path.exists()


def test_a_websocket_under_api_is_refused(client: TestClient, app: FastAPI) -> None:
    @app.websocket("/api/socket")
    async def socket_route(websocket: WebSocket) -> None:
        await websocket.accept()

    with pytest.raises(WebSocketDisconnect), client.websocket_connect("/api/socket"):
        pass


# Cross-site requests


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE"])
def test_change_without_header_is_refused(admin_client: TestClient, method: str) -> None:
    del admin_client.headers["X-Tankobox"]

    assert admin_client.request(method, "/api/logout").status_code == 403
    assert admin_client.get("/api/me").status_code == 200


@pytest.mark.parametrize("path", ["/api/setup", "/api/login"])
def test_setup_and_login_need_the_header_too(client: TestClient, path: str) -> None:
    del client.headers["X-Tankobox"]
    assert client.post(path, json={}).status_code == 403


@pytest.mark.parametrize(
    "origin, host, allowed",
    [
        ("http://testserver", "testserver", True),
        ("https://testserver", "testserver", True),
        ("https://TestServer:443", "testserver", True),
        ("http://testserver:8080", "testserver:8080", True),
        ("http://[::1]:8080", "[::1]:8080", True),
        ("http://testserver:8080", "testserver", False),
        ("http://evil.example", "testserver", False),
        ("http://testserver.evil.example", "testserver", False),
        ("http://testserver@evil.example", "testserver", False),
        ("http://testserver:port", "testserver", False),
        ("http://[", "testserver", False),
        ("testserver", "testserver", False),
        ("null", "testserver", False),
        ("", "testserver", False),
    ],
)
def test_origin_must_match_the_host(
    client: TestClient, admin: str, origin: str, host: str, allowed: bool
) -> None:
    response = log_in(client, headers={"Origin": origin, "Host": host})

    assert response.status_code == (200 if allowed else 403)


@pytest.mark.parametrize("peer, status", [(PROXY, 200), ("198.51.100.1", 403)])
def test_forwarded_host_counts_only_from_a_trusted_proxy(
    app: FastAPI, admin: str, peer: str, status: int
) -> None:
    headers = {"Origin": "https://comics.example", "X-Forwarded-Host": "comics.example"}

    assert log_in(make_client(app, peer), headers=headers).status_code == status


# Cookies and sessions


def cookie_of(response: httpx2.Response) -> set[str]:
    return {part.strip().lower() for part in response.headers["set-cookie"].split(";")[1:]}


def test_cookie_is_secure_only_over_https(app: FastAPI, client: TestClient, admin: str) -> None:
    plain = log_in(client)
    direct = log_in(TestClient(app, base_url="https://testserver", headers=HEADER))
    proxied = log_in(make_client(app, PROXY), headers={"X-Forwarded-Proto": "https"})

    for response in (plain, direct, proxied):
        assert {"httponly", "samesite=lax", "path=/", "max-age=2592000"} <= cookie_of(response)
    assert "secure" not in cookie_of(plain)
    assert "secure" in cookie_of(direct)
    assert "secure" in cookie_of(proxied)


def test_untrusted_proxy_header_is_ignored(client: TestClient, admin: str) -> None:
    response = log_in(client, headers={"X-Forwarded-Proto": "https"})

    assert response.status_code == 200
    assert "secure" not in cookie_of(response)


def test_every_login_gets_a_new_token_stored_only_as_a_hash(
    client: TestClient, admin: str, engine: Engine
) -> None:
    client.cookies.clear()
    with write_transaction(session_factory(engine)) as session:
        session.execute(delete(LoginSession))
    first = log_in(client).cookies["tankobox_session"]
    second = log_in(client).cookies["tankobox_session"]

    assert first != second
    assert len(first) >= 32
    stored = {row.token_hash for row in sessions_stored(engine)}
    assert len(stored) == 2
    assert not stored & {first, second}


def test_logout_ends_the_session_on_the_server(admin_client: TestClient, engine: Engine) -> None:
    token = admin_client.cookies["tankobox_session"]
    before = len(sessions_stored(engine))

    response = admin_client.post("/api/logout")

    assert response.status_code == 204
    assert "max-age=0" in cookie_of(response)
    assert len(sessions_stored(engine)) == before - 1
    admin_client.cookies.set("tankobox_session", token)
    assert admin_client.get("/api/me").status_code == 401


def test_an_expired_session_is_refused_and_later_removed(
    admin_client: TestClient, engine: Engine
) -> None:
    set_expiry(engine, datetime.now(UTC) - timedelta(seconds=1))

    assert admin_client.get("/api/me").status_code == 401
    assert log_in(admin_client).status_code == 200
    assert len(sessions_stored(engine)) == 1


def test_a_session_is_renewed_at_most_once_a_day(admin_client: TestClient, engine: Engine) -> None:
    almost_fresh = datetime.now(UTC) + timedelta(days=29, hours=1)
    set_expiry(engine, almost_fresh)

    unchanged = admin_client.get("/api/me")

    assert "set-cookie" not in unchanged.headers
    assert {row.expires_at for row in sessions_stored(engine)} == {almost_fresh}

    set_expiry(engine, datetime.now(UTC) + timedelta(days=2))
    renewed = admin_client.get("/api/me")

    assert "max-age=2592000" in cookie_of(renewed)
    assert renewed.cookies["tankobox_session"] == admin_client.cookies["tankobox_session"]
    latest = max(row.expires_at for row in sessions_stored(engine))
    assert latest > datetime.now(UTC) + timedelta(days=29, hours=23)


def test_logging_out_is_not_undone_by_renewal(admin_client: TestClient, engine: Engine) -> None:
    set_expiry(engine, datetime.now(UTC) + timedelta(days=2))

    response = admin_client.post("/api/logout")

    (cookie,) = response.headers.get_list("set-cookie")
    assert "Max-Age=0" in cookie


# Login limits


def test_wrong_password_and_unknown_user_look_the_same(
    client: TestClient, admin: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    checked: list[str] = []
    real_verify = argon2.PasswordHasher.verify

    def record(self: argon2.PasswordHasher, stored: str, password: str) -> bool:
        checked.append(stored.rsplit("$", 2)[0])
        return real_verify(self, stored, password)

    monkeypatch.setattr(argon2.PasswordHasher, "verify", record)

    wrong = log_in(client, "not the password")
    unknown = log_in(client, username="nobody")

    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json()
    # One check each, at the same cost.
    assert len(checked) == 2
    assert checked[0] == checked[1]
    assert checked[0].startswith("$argon2id$")


def test_login_before_setup_is_refused(client: TestClient) -> None:
    assert log_in(client).status_code == 401


@pytest.mark.parametrize("changes", [{"password": "x" * 1025}, {"username": "x" * 65}])
def test_overlong_credentials_are_never_hashed(
    client: TestClient, admin: str, monkeypatch: pytest.MonkeyPatch, changes: dict[str, str]
) -> None:
    def never(*args: object) -> None:
        raise AssertionError("hashed")

    monkeypatch.setattr(argon2.PasswordHasher, "verify", never)

    assert (
        client.post(
            "/api/login", json={"username": "rick", "password": PASSWORD} | changes
        ).status_code
        == 422
    )


def chunks(size: int) -> Iterator[bytes]:
    """A body sent without saying how long it is."""
    for _ in range(size // 1000):
        yield b"x" * 1000


def post_body(client: TestClient, path: str, size: int, declared: bool) -> httpx2.Response:
    body = b"x" * size if declared else chunks(size)
    return client.post(path, content=body, headers={"Content-Type": "application/json"})


def assert_too_large(response: httpx2.Response) -> None:
    assert response.status_code == 413
    assert response.json() == {"detail": "The request body is too large."}
    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Referrer-Policy"] == "same-origin"
    assert "default-src 'self'" in response.headers["Content-Security-Policy"]


def errors_logged(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [record for record in caplog.records if record.levelno >= logging.ERROR]


@pytest.mark.parametrize("declared", [True, False])
def test_a_huge_body_is_refused_quietly(
    client: TestClient, caplog: pytest.LogCaptureFixture, declared: bool
) -> None:
    response = post_body(client, "/api/login", 100_000, declared)

    assert ("content-length" in response.request.headers) == declared
    assert_too_large(response)
    assert errors_logged(caplog) == []


@pytest.mark.parametrize("declared", [True, False])
def test_a_route_may_allow_a_larger_body(
    admin_client: TestClient, app: FastAPI, caplog: pytest.LogCaptureFixture, declared: bool
) -> None:
    @app.post("/api/upload")
    @allow_body(200_000)
    async def upload(request: Request) -> int:
        return len(await request.body())

    @app.post("/api/parsed-upload")
    @allow_body(200_000)
    def parsed(body: str = Body()) -> int:
        return len(body)

    assert post_body(admin_client, "/api/upload", 100_000, declared).json() == 100_000
    assert_too_large(post_body(admin_client, "/api/upload", 300_000, declared))
    assert_too_large(post_body(admin_client, "/api/parsed-upload", 300_000, declared))
    assert errors_logged(caplog) == []


def test_login_takes_the_username_as_setup_does(client: TestClient, admin: str) -> None:
    response = log_in(client, username="  rick ")

    assert response.status_code == 200
    assert response.json() == {"username": "rick"}


def test_a_blocked_address_is_logged_once(
    client: TestClient, admin: str, caplog: pytest.LogCaptureFixture
) -> None:
    for _ in range(8):
        log_in(client, "not the password")

    blocks = [r for r in caplog.records if "blocked" in r.getMessage()]
    assert [(r.levelname, ADDRESS in r.getMessage()) for r in blocks] == [("WARNING", True)]


def test_a_refused_origin_is_logged_a_bounded_number_of_times(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    for _ in range(20):
        log_in(client, headers={"Origin": "http://evil.example"})

    refused = [r for r in caplog.records if "evil.example" in r.getMessage()]
    assert len(refused) == 5
    assert refused[0].levelname == "WARNING"
    assert "testserver" in refused[0].getMessage()


def test_too_many_logins_waiting_are_turned_away_uncounted(
    app: FastAPI, client: TestClient, admin: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    finish = threading.Event()
    real_verify = argon2.PasswordHasher.verify

    def slow(self: argon2.PasswordHasher, stored: str, password: str) -> bool:
        finish.wait(10)
        return real_verify(self, stored, password)

    monkeypatch.setattr(argon2.PasswordHasher, "verify", slow)

    def from_address(proxy: TestClient, number: int) -> httpx2.Response:
        return log_in(proxy, "wrong", headers={"X-Forwarded-For": f"198.51.100.{number}"})

    with make_client(app, PROXY) as proxy, ThreadPoolExecutor(8) as pool:
        waiting = [pool.submit(from_address, proxy, number) for number in range(8)]
        try:
            deadline = time.monotonic() + 10
            while app.state.hashing.pending < 8:
                assert time.monotonic() < deadline
                time.sleep(0.01)
            turned_away = [from_address(proxy, 99) for _ in range(6)]
        finally:
            finish.set()
        assert [login.result().status_code for login in waiting] == [401] * 8
        after = [from_address(proxy, 99).status_code for _ in range(6)]

    assert [response.status_code for response in turned_away] == [503] * 6
    assert int(turned_away[0].headers["Retry-After"]) > 0
    assert after == [401] * 5 + [429]


def test_sixth_login_attempt_is_blocked(app: FastAPI, client: TestClient, admin: str) -> None:
    assert [log_in(client, "not the password").status_code for _ in range(5)] == [401] * 5

    blocked = log_in(client)

    assert blocked.status_code == 429
    assert 890 <= int(blocked.headers["Retry-After"]) <= 900
    assert log_in(make_client(app, "203.0.113.6")).status_code == 200


def test_successful_logins_are_not_counted(client: TestClient, admin: str) -> None:
    assert [log_in(client).status_code for _ in range(8)] == [200] * 8


def test_attempts_at_once_cannot_pass_the_limit(client: TestClient, admin: str) -> None:
    with ThreadPoolExecutor(12) as pool:
        codes = list(pool.map(lambda _: log_in(client, "wrong").status_code, range(12)))

    assert sorted(codes) == [401] * 5 + [429] * 7


@pytest.mark.parametrize(
    "peer, forwarded, then, blocked",
    [
        # Each client behind the proxy has a limit of its own.
        (PROXY, "198.51.100.1", "198.51.100.2", False),
        # What the client put in front of the proxy's entry is ignored.
        (PROXY, "1.1.1.1, 198.51.100.1", "2.2.2.2, 198.51.100.1", True),
        # Trusted hops are passed over, from the right.
        (PROXY, "198.51.100.1, 172.16.4.4", "198.51.100.1, 172.20.0.9", True),
        # A peer that is not a proxy can't choose its address.
        ("198.51.100.9", "1.1.1.1", "2.2.2.2", True),
        # One IPv6 network is one client.
        (PROXY, "2001:db8:1:2::1", "2001:db8:1:2:ffff::9", True),
        (PROXY, "2001:db8:1:2::1", "2001:db8:1:3::1", False),
        # IPv4 written as IPv6 is the same address.
        (PROXY, "198.51.100.1", "::ffff:198.51.100.1", True),
        ("::ffff:10.0.0.1", "198.51.100.1", "198.51.100.2", False),
        # A malformed entry counts against the last hop that could be trusted.
        (PROXY, "198.51.100.1, garbage", "unknown", True),
        (PROXY, "", ",,,", True),
    ],
)
def test_forwarded_addresses_count_only_from_trusted_proxies(
    app: FastAPI,
    client: TestClient,
    admin: str,
    peer: str,
    forwarded: str,
    then: str,
    blocked: bool,
) -> None:
    proxy = make_client(app, peer)
    for _ in range(5):
        log_in(proxy, "wrong", headers={"X-Forwarded-For": forwarded})

    response = log_in(proxy, headers={"X-Forwarded-For": then})

    assert response.status_code == (429 if blocked else 200)


def test_hashing_blocks_neither_other_requests_nor_the_database(
    client: TestClient, admin: str, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    hashing, finish = threading.Event(), threading.Event()
    real_verify = argon2.PasswordHasher.verify

    def slow(self: argon2.PasswordHasher, stored: str, password: str) -> bool:
        hashing.set()
        finish.wait(10)
        return real_verify(self, stored, password)

    monkeypatch.setattr(argon2.PasswordHasher, "verify", slow)

    with ThreadPoolExecutor(1) as pool:
        login = pool.submit(log_in, client)
        assert hashing.wait(10)
        try:
            client.get("/api/health")
            with write_transaction(session_factory(engine)) as session:
                session.merge(Setting(key="test", value="written during a login"))
            assert not login.done()
        finally:
            finish.set()
        assert login.result().status_code == 200


def test_a_password_changed_during_login_gives_no_session(
    client: TestClient, admin: str, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_verify = argon2.PasswordHasher.verify

    def reset_meanwhile(self: argon2.PasswordHasher, stored: str, password: str) -> bool:
        with write_transaction(session_factory(engine)) as session:
            session.execute(update(Admin).values(password_hash="changed"))
        return real_verify(self, stored, password)

    monkeypatch.setattr(argon2.PasswordHasher, "verify", reset_meanwhile)
    before = len(sessions_stored(engine))

    assert log_in(client).status_code == 401
    assert len(sessions_stored(engine)) == before


# Behind a path prefix


@pytest.mark.parametrize("root_path", ["/a", "/api", "/api/", "/ap", "/"])
@pytest.mark.parametrize("path", ["/api/zz", "/a/api/zz", "/api/api/zz"])
def test_a_root_path_opens_nothing(app: FastAPI, root_path: str, path: str) -> None:
    app.get("/api/zz")(lambda: "secret")
    behind = TestClient(app, root_path=root_path, headers=HEADER)

    assert "secret" not in behind.get(path).text


def test_the_api_works_behind_a_root_path(app: FastAPI, client: TestClient, admin: str) -> None:
    behind = TestClient(app, root_path="/a", headers=HEADER)

    assert behind.get("/a/api/health").status_code != 401
    assert behind.get("/a/api/me").status_code == 401
    assert log_in(behind).status_code == 200


# Renewal that cannot happen


def test_a_locked_database_does_not_fail_a_request_that_would_renew(
    admin_client: TestClient, app: FastAPI, engine: Engine
) -> None:
    due = datetime.now(UTC) + timedelta(days=2)
    set_expiry(engine, due)

    def impatient(connection: DBAPIConnection, record: object) -> None:
        connection.cursor().execute("PRAGMA busy_timeout=50")

    event.listen(app.state.engine, "connect", impatient)
    app.state.engine.dispose()
    with write_transaction(session_factory(engine)):
        response = admin_client.get("/api/me")

    assert response.status_code == 200
    assert "set-cookie" not in response.headers
    assert {row.expires_at for row in sessions_stored(engine)} == {due}


def make_read_only(app: FastAPI) -> None:
    """The app's connections can read the database but not write to it, as if it could not."""

    def read_only(connection: DBAPIConnection, record: object) -> None:
        connection.cursor().execute("PRAGMA query_only=ON")

    event.listen(app.state.engine, "connect", read_only)
    app.state.engine.dispose()


def test_a_database_that_cannot_write_does_not_fail_a_request_that_would_renew(
    admin_client: TestClient, app: FastAPI, engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    due = datetime.now(UTC) + timedelta(days=2)
    set_expiry(engine, due)
    make_read_only(app)

    response = admin_client.get("/api/me")

    assert response.status_code == 200
    assert "set-cookie" not in response.headers
    assert {row.expires_at for row in sessions_stored(engine)} == {due}
    assert "a session could not be renewed" in caplog.text


@pytest.mark.parametrize(
    "url, body",
    [("/api/logout", None), ("/api/login", {"username": "rick", "password": PASSWORD})],
)
def test_a_write_that_fails_for_another_reason_than_a_lock_is_a_500(
    admin_client: TestClient,
    app: FastAPI,
    caplog: pytest.LogCaptureFixture,
    url: str,
    body: object,
) -> None:
    make_read_only(app)

    response = admin_client.post(url, json=body)

    assert response.status_code == 500
    assert response.json() == {"detail": "Something went wrong. The log has the details."}
    assert "retry-after" not in response.headers
    assert [record.message for record in errors_logged(caplog)] == ["a request failed"]
    assert "readonly database" in caplog.text
    assert PASSWORD not in caplog.text


def test_a_logout_during_renewal_signs_the_request_out(
    admin_client: TestClient, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    set_expiry(engine, datetime.now(UTC) + timedelta(days=2))

    real_write = SqliteUnitOfWork.write

    def log_out_first(uow: SqliteUnitOfWork) -> AbstractContextManager[SqliteRepositories]:
        with write_transaction(session_factory(engine)) as session:
            session.execute(delete(LoginSession))
        return real_write(uow)

    monkeypatch.setattr(SqliteUnitOfWork, "write", log_out_first)

    assert admin_client.get("/api/me").status_code == 401
    assert sessions_stored(engine) == []


# Health


def set_heartbeat(engine: Engine, age: timedelta) -> None:
    JobQueue(
        SqliteUnitOfWork(session_factory(engine)), clock=lambda: datetime.now(UTC) - age
    ).worker_heartbeat()


def test_health_reports_a_stopped_worker(client: TestClient, engine: Engine) -> None:
    set_heartbeat(engine, timedelta(seconds=5))
    healthy = client.get("/api/health")
    set_heartbeat(engine, timedelta(seconds=65))
    stopped = client.get("/api/health")

    assert (healthy.status_code, healthy.json()) == (
        200,
        {"status": "ok", "web": True, "database": True, "worker": True},
    )
    assert (stopped.status_code, stopped.json()) == (
        503,
        {"status": "unhealthy", "web": True, "database": True, "worker": False},
    )


@pytest.mark.parametrize(
    "damage",
    ["DROP TABLE setting", f"UPDATE setting SET value = 'x' WHERE key = '{HEARTBEAT_KEY}'"],
)
def test_health_reports_a_broken_database(client: TestClient, engine: Engine, damage: str) -> None:
    set_heartbeat(engine, timedelta(0))
    with engine.begin() as connection:
        connection.execute(text(damage))

    response = client.get("/api/health")

    assert response.status_code == 503
    assert response.json() == {
        "status": "unhealthy",
        "web": True,
        "database": False,
        "worker": False,
    }


@pytest.mark.parametrize("age, status", [(timedelta(0), 200), (timedelta(seconds=65), 503)])
def test_health_answers_head_without_login(
    client: TestClient, engine: Engine, age: timedelta, status: int
) -> None:
    set_heartbeat(engine, age)

    response = client.head("/api/health")

    assert response.status_code == status


def test_a_broken_database_is_logged_when_it_breaks_and_when_it_recovers(
    client: TestClient, engine: Engine, caplog: pytest.LogCaptureFixture
) -> None:
    def rename(old: str, new: str) -> None:
        with engine.begin() as connection:
            connection.execute(text(f"ALTER TABLE {old} RENAME TO {new}"))

    for _ in range(2):
        rename("setting", "hidden")
        for _ in range(3):
            client.get("/api/health")
        rename("hidden", "setting")
        for _ in range(3):
            client.get("/api/health")

    logged = [r.levelname for r in caplog.records if r.name == "tankobox.web.routes.health"]
    assert logged == ["ERROR", "INFO", "ERROR", "INFO"]


# Headers, errors and logs


def test_api_responses_are_not_cached_and_carry_security_headers(client: TestClient) -> None:
    for response in (client.get("/api/setup"), client.get("/api/me"), client.post("/api/login")):
        assert response.headers["Cache-Control"] == "no-store"
        assert response.headers["X-Content-Type-Options"] == "nosniff"
        assert response.headers["Referrer-Policy"] == "same-origin"
        policy = response.headers["Content-Security-Policy"]
        assert "default-src 'self'" in policy
        assert "frame-ancestors 'none'" in policy
        assert "http" not in policy


def test_a_route_may_choose_its_own_caching(admin_client: TestClient, app: FastAPI) -> None:
    @app.get("/api/image")
    def image() -> Response:
        return Response(b"x", headers={"Cache-Control": "private, max-age=60"})

    assert admin_client.get("/api/image").headers.get_list("Cache-Control") == [
        "private, max-age=60"
    ]


def test_an_unexpected_error_says_nothing_and_is_logged(
    admin_client: TestClient, app: FastAPI, caplog: pytest.LogCaptureFixture
) -> None:
    @app.get("/api/broken")
    def broken() -> None:
        raise RuntimeError("secret detail")

    response = admin_client.get("/api/broken")

    assert response.status_code == 500
    assert response.json() == {"detail": "Something went wrong. The log has the details."}
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert "secret detail" in caplog.text


def test_logs_never_contain_the_password(
    client: TestClient, setup_code: str, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    create_admin(client, "22222222")
    create_admin(client, setup_code, password="short")
    create_admin(client, setup_code)
    token = client.cookies["tankobox_session"]
    log_in(client, "a wrong password")
    log_in(client)
    client.get("/api/me")
    client.post("/api/logout")

    logged = " ".join(
        f"{record.getMessage()} {record.args} {record.exc_text}"
        for phase in ("setup", "call")
        for record in caplog.get_records(phase)
    )
    assert "Login failed" in logged
    for secret in (PASSWORD, "a wrong password", "short", token, "$argon2"):
        assert secret not in logged


# The server


def free_port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def wait_for(request: Callable[[], object]) -> None:
    deadline = time.monotonic() + 15
    while True:
        try:
            request()
            return
        except urllib.error.URLError:
            assert time.monotonic() < deadline, "the server did not start"
            time.sleep(0.05)


def test_the_server_logs_json_and_trusts_no_forwarded_headers(
    app: FastAPI, settings: Settings
) -> None:
    port = free_port()
    env = os.environ | {
        "TANKOBOX_CONFIG_DIR": str(settings.config_dir),
        "TANKOBOX_PORT": str(port),
    }
    server = subprocess.Popen(
        [sys.executable, "-c", "from tankobox.web.app import run; run(host='127.0.0.1')"],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    base = f"http://127.0.0.1:{port}"
    try:
        wait_for(lambda: urllib.request.urlopen(f"{base}/api/setup", timeout=5).close())
        # Uvicorn would believe this from 127.0.0.1 if left to itself.
        forged = urllib.request.Request(
            f"{base}/api/setup", headers={"X-Forwarded-For": "198.51.100.7"}
        )
        with urllib.request.urlopen(forged, timeout=5) as response:
            assert "server" not in response.headers
    finally:
        server.terminate()
        output, errors = server.communicate(timeout=15)

    records = [json.loads(line) for line in output.splitlines()]
    assert errors == ""
    assert logged_codes([logging.makeLogRecord({"msg": r["message"]}) for r in records])
    access = [r["message"] for r in records if r["logger"] == "uvicorn.access"]
    assert access
    assert all(message.startswith("127.0.0.1:") for message in access)


def test_the_api_description_can_be_printed_without_a_server(
    capsys: pytest.CaptureFixture[str], settings: Settings
) -> None:
    openapi.main()

    assert json.loads(capsys.readouterr().out) == create_app(settings).openapi()
