"""The jobs routes and the live event stream, against a real server."""

import asyncio
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Collection, Iterator
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Any

import anyio
import httpx2 as httpx
import pytest
import uvicorn
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, event
from starlette.types import Message

from tankobox.application.jobs import Job, JobQueue, Lane
from tankobox.config import Settings
from tankobox.domain.comic import LibraryType
from tankobox.infrastructure.db import session_factory, upgrade
from tankobox.infrastructure.tables import Library
from tankobox.web import events
from tankobox.web.app import create_app


@pytest.fixture(autouse=True)
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(events, "POLL_SECONDS", 0.05)


@pytest.fixture
def app(engine: Engine, tmp_path: Path) -> Iterator[FastAPI]:
    upgrade(engine)
    app = create_app(Settings(config_dir=tmp_path, libraries_dir=tmp_path / "libraries"))
    yield app
    # A test that never starts it has no shutdown to close its connections.
    app.state.engine.dispose()


@pytest.fixture
def queue(engine: Engine) -> JobQueue:
    return JobQueue(session_factory(engine))


@pytest.fixture
def token(app: FastAPI) -> str:
    auth = app.state.auth
    return auth.create_admin(auth.issue_setup_code(), "admin", "correct horse battery")


@pytest.fixture
def client(app: FastAPI, token: str) -> Iterator[TestClient]:
    with TestClient(app, headers={"X-Tankobox": "1"}) as client:
        client.cookies.set("tankobox_session", token)
        yield client


@contextmanager
def serving(app: FastAPI) -> Iterator[str]:
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_config=None))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    until = time.monotonic() + 10
    while not server.started:
        assert time.monotonic() < until
        time.sleep(0.01)
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        app.state.events.stop()
        server.should_exit = True
        thread.join(10)


@pytest.fixture
def server(app: FastAPI) -> Iterator[str]:
    with serving(app) as address:
        yield address


class Stream:
    """The events of one open stream, read as they come."""

    def __init__(self, response: httpx.Response) -> None:
        self.response = response
        self.comments: list[str] = []
        self._lines = response.iter_lines()

    def next(self) -> tuple[str, dict[str, Any]]:
        name = ""
        for line in self._lines:
            if line.startswith(":"):
                self.comments.append(line)
            elif line.startswith("event: "):
                name = line.removeprefix("event: ")
            elif line.startswith("data: "):
                return name, json.loads(line.removeprefix("data: "))
        raise StopIteration

    def until(self, wanted: Callable[[str, dict[str, Any]], bool]) -> dict[str, Any]:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            name, data = self.next()
            if wanted(name, data):
                return data
        raise AssertionError("no such event")

    def next_line(self) -> str:
        return next(self._lines)

    def ended(self) -> bool:
        for _ in self._lines:
            pass
        return True


@contextmanager
def stream(address: str, token: str) -> Iterator[Stream]:
    cookies = {"tankobox_session": token}
    with (
        httpx.Client(base_url=address, cookies=cookies, timeout=10) as client,
        client.stream("GET", "/api/events") as response,
    ):
        yield Stream(response)


def claim(queue: JobQueue, payload: dict[str, Any] | None = None) -> Job:
    queue.enqueue("scan", payload or {"library_id": 1}, Lane.SCAN)
    job = queue.claim(Lane.SCAN, "test")
    assert job is not None
    return job


def test_events_stream_reports_job_progress(
    server: str, token: str, queue: JobQueue, engine: Engine
) -> None:
    job = claim(queue)
    queue.progress(job, 1, 4, "Reading comics")
    with session_factory(engine).begin() as session:
        session.add(Library(name="L", type=LibraryType.COMICS, root_path=""))

    with stream(server, token) as events_:
        headers = events_.response.headers
        assert headers["content-type"].startswith("text/event-stream")
        assert headers["cache-control"] == "no-store"
        assert headers["x-accel-buffering"] == "no"
        assert events_.until(lambda name, data: name == "library")["comic_count"] == 0
        first = events_.until(lambda name, data: name == "job")
        assert first == {
            "id": job.id,
            "kind": "scan",
            "state": "running",
            "done": 1,
            "total": 4,
            "message": "Reading comics",
            "library_id": 1,
            "created_at": first["created_at"],
            "failure_count": 0,
        }

        queue.item_failed(job, "a.cbz", "damaged")
        queue.progress(job, 4, 4, "Reading comics")
        queue.finish(job)
        done = events_.until(lambda name, data: data.get("state") == "done_with_errors")
        assert (done["done"], done["failure_count"]) == (4, 1)


def test_a_removed_library_is_reported(server: str, token: str, engine: Engine) -> None:
    with session_factory(engine).begin() as session:
        session.add(Library(name="L", type=LibraryType.COMICS, root_path=""))
    with stream(server, token) as events_:
        events_.until(lambda name, data: name == "library")
        with session_factory(engine).begin() as session:
            session.delete(session.get_one(Library, 1))
        removed = events_.until(lambda name, data: "removed" in data)

    assert removed == {"id": 1, "removed": True}


def test_only_changes_follow_and_the_connection_is_kept_alive(
    server: str, token: str, queue: JobQueue, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(events, "KEEPALIVE_SECONDS", 0.2)
    job = claim(queue)
    with stream(server, token) as events_:
        events_.until(lambda name, data: name == "job")
        threading.Timer(0.6, queue.progress, (job, 1, 2, "x")).start()
        _, data = events_.next()

    assert data["done"] == 1
    assert events_.comments.count(": ping") >= 2


def test_the_database_is_not_asked_once_per_connection(
    app: FastAPI, server: str, token: str
) -> None:
    statements: list[str] = []
    event.listen(app.state.engine, "before_cursor_execute", lambda *a: statements.append(a[2]))
    with stream(server, token), stream(server, token), stream(server, token):
        time.sleep(0.3)
        statements.clear()
        time.sleep(1)

    polls = sum("FROM session" in s for s in statements)
    # Twenty polls a second here, however many are listening.
    assert 0 < polls <= 22


def test_nothing_is_polled_while_nobody_listens(app: FastAPI, server: str) -> None:
    statements: list[str] = []
    event.listen(app.state.engine, "before_cursor_execute", lambda *a: statements.append(a[2]))
    time.sleep(0.4)

    assert statements == []


@pytest.mark.parametrize("how", ["logged out", "expired"])
def test_the_stream_ends_with_the_session(
    app: FastAPI, server: str, token: str, engine: Engine, how: str
) -> None:
    with stream(server, token) as events_:
        time.sleep(0.2)
        before = time.monotonic()
        if how == "logged out":
            app.state.auth.log_out(token)
        else:
            with engine.begin() as connection:
                connection.exec_driver_sql("UPDATE session SET expires_at = '2000-01-01'")
        assert events_.ended()

    assert time.monotonic() - before < 2


def test_the_stream_ends_when_the_server_stops(app: FastAPI, server: str, token: str) -> None:
    with stream(server, token) as events_:
        time.sleep(0.2)
        before = time.monotonic()
        app.state.events.stop()
        assert events_.ended()

    assert time.monotonic() - before < 2


def test_the_server_stops_at_once_with_a_stream_open(
    app: FastAPI, token: str, tmp_path: Path
) -> None:
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    env = os.environ | {"TANKOBOX_CONFIG_DIR": str(tmp_path), "TANKOBOX_PORT": str(port)}
    command = "from tankobox.web.app import run; run(host='127.0.0.1')"
    server = subprocess.Popen(
        [sys.executable, "-c", command], env=env, stdout=subprocess.PIPE, text=True
    )
    address = f"http://127.0.0.1:{port}"
    try:
        deadline = time.monotonic() + 20
        while True:
            with suppress(httpx.TransportError):
                httpx.get(f"{address}/api/setup")
                break
            assert time.monotonic() < deadline, "the server did not start"
            time.sleep(0.05)
        with stream(address, token) as events_:
            events_.next_line()
            before = time.monotonic()
            server.send_signal(signal.SIGTERM)
            assert events_.ended()
            output, _ = server.communicate(timeout=15)
    finally:
        server.kill()
        server.wait()

    # Well inside the three seconds after which uvicorn cuts requests off, and logs that it did.
    assert time.monotonic() - before < 2
    assert "Cancel" not in output


def test_the_number_of_streams_is_limited(
    server: str, token: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(events, "MAX_STREAMS", 1)
    with stream(server, token) as first:
        time.sleep(0.2)
        with stream(server, token) as second:
            assert second.response.status_code == 503
            assert second.response.headers["retry-after"]
        assert first.response.status_code == 200
    # Its place is given up when it closes.
    time.sleep(0.5)
    with stream(server, token) as third:
        assert third.response.status_code == 200


def test_a_stream_needs_a_session(server: str) -> None:
    with stream(server, "wrong") as events_:
        assert events_.response.status_code == 401


@pytest.mark.parametrize("leaves", [True, False], ids=["gone", "not reading"])
def test_a_reader_that_goes_or_stalls_gives_up_its_place(
    monkeypatch: pytest.MonkeyPatch, leaves: bool
) -> None:
    monkeypatch.setattr(events, "SEND_SECONDS", 0.2)
    sent: list[Message] = []
    hub = events.EventHub(lambda watched: events.Reading({}, {}, frozenset({"s"})))

    async def receive() -> Message:
        if leaves:
            await anyio.sleep(0.2)
            return {"type": "http.disconnect"}
        await anyio.sleep_forever()

    async def send(message: Message) -> None:
        sent.append(message)
        # A full buffer that never drains.
        if not leaves and len(sent) > 1:
            await anyio.sleep_forever()

    async def main() -> None:
        with anyio.fail_after(5):
            await events.EventStream(hub, "s")({"type": "http"}, receive, send)

    anyio.run(main)

    assert hub.listeners == 0
    assert [message["type"] for message in sent][:2] == [
        "http.response.start",
        "http.response.body",
    ]


def test_reads_that_fail_are_logged_once_and_tried_again(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    monkeypatch.setattr(events, "POLL_SECONDS", 0.01)
    reads = 0

    def read(watched: Collection[int]) -> events.Reading:
        nonlocal reads
        reads += 1
        if reads < 3:
            raise RuntimeError("the database is away")
        return events.Reading({}, {}, frozenset())

    async def main() -> None:
        hub = events.EventHub(read)
        hub.listeners = 1
        running = asyncio.create_task(hub.run())
        with anyio.fail_after(5):
            assert await hub.after(hub.mark()) is not None
        hub.stop()
        await running

    anyio.run(main)

    assert [r.message for r in caplog.records] == ["the live updates could not be read"]


def test_jobs_are_listed_newest_first_with_their_failures(
    client: TestClient, queue: JobQueue
) -> None:
    old = claim(queue)
    for index in range(60):
        queue.item_failed(old, f"{index:02}.cbz", "damaged")
    queue.finish(old)
    queue.enqueue("cover", {"comic_id": 1, "fingerprint": "secret"}, Lane.INTERACTIVE)

    jobs = client.get("/api/jobs").json()

    assert [(job["kind"], job["state"]) for job in jobs] == [
        ("cover", "queued"),
        ("scan", "done_with_errors"),
    ]
    assert "payload" not in jobs[0] and "secret" not in client.get("/api/jobs").text
    assert jobs[1]["library_id"] == 1
    assert jobs[1]["failure_count"] == 60
    assert len(jobs[1]["failures"]) == 50
    assert jobs[1]["failures"][0] == {"item": "00.cbz", "reason": "damaged"}
    assert len(client.get("/api/jobs", params={"limit": 1}).json()) == 1
    assert client.get("/api/jobs", params={"limit": 101}).status_code == 422


def test_cancel_and_retry(client: TestClient, queue: JobQueue) -> None:
    job = claim(queue)

    assert client.post(f"/api/jobs/{job.id}/retry").json()["code"] == "job_not_retryable"
    assert client.post(f"/api/jobs/{job.id}/cancel").status_code == 204
    again = client.post(f"/api/jobs/{job.id}/cancel")
    assert (again.status_code, again.json()["code"]) == (409, "job_not_cancellable")
    assert client.post(f"/api/jobs/{job.id}/retry").status_code == 409

    failed = claim(queue)
    queue.fail(failed, "Something went wrong.")
    assert client.post(f"/api/jobs/{failed.id}/retry").status_code == 204
    assert [job["state"] for job in client.get("/api/jobs").json()] == ["queued", "cancelled"]
    assert client.post("/api/jobs/999/cancel").status_code == 404
    assert client.post("/api/jobs/999/retry").status_code == 404


@pytest.mark.parametrize(
    ("method", "url"),
    [("GET", "/api/jobs"), ("GET", "/api/events"), ("POST", "/api/jobs/1/cancel")],
)
def test_signing_in_is_needed(client: TestClient, method: str, url: str) -> None:
    client.cookies.clear()

    assert client.request(method, url).status_code == 401
