"""What is cleared away after a scan: old finished jobs."""

import shutil
import threading
from pathlib import Path

import pytest
from sqlalchemy import Engine, func, select
from test_scanning import Env, book

from tankobox.application.jobs import (
    KEPT_PER_KIND,
    NEWEST_STREAMED,
    JobContext,
    JobState,
    Lane,
)
from tankobox.infrastructure.db import upgrade
from tankobox.infrastructure.job_repository import SqliteJobs
from tankobox.infrastructure.tables import Job as JobRow


@pytest.fixture
def env(engine: Engine, tmp_path: Path) -> Env:
    upgrade(engine)
    return Env(engine, tmp_path)


def test_a_tidy_up_that_fails_does_not_fail_the_scan(
    env: Env, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def fail(*args: object) -> None:
        raise OSError(5, "Input/output error")

    monkeypatch.setattr(SqliteJobs, "drop_finished", fail)
    book(env.root / "a.cbz", 1)

    assert env.scan().state is JobState.DONE
    assert "Input/output error" in caplog.text


def jobs_kept(env: Env) -> int:
    with env.sessions() as session:
        return session.scalars(select(func.count()).select_from(JobRow)).one()


@pytest.mark.parametrize("offline", [False, True], ids=["scanned", "offline"])
def test_a_scan_drops_the_finished_jobs_beyond_the_newest(env: Env, offline: bool) -> None:
    book(env.root / "a.cbz", 1)
    env.scan()
    if offline:
        shutil.rmtree(env.root)
    runs = NEWEST_STREAMED + 5

    for _ in range(runs):
        previous = env.scan()

    # The one that ran the last tidy-up was still running then.
    assert jobs_kept(env) == NEWEST_STREAMED
    assert KEPT_PER_KIND < NEWEST_STREAMED
    [(latest, _)] = env.queue.latest_scans(1)
    assert latest.id == previous.id


def test_tidying_drops_every_old_job_a_few_at_a_time(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    for _ in range(NEWEST_STREAMED + 9):
        env.queue.enqueue("other", {}, Lane.LONG)
        job = env.queue.claim(Lane.LONG, "test")
        assert job is not None
        env.queue.finish(job)
    monkeypatch.setattr("tankobox.application.jobs._DROPPED_AT_ONCE", 4)

    assert env.queue.prune() == 9
    assert jobs_kept(env) == NEWEST_STREAMED


def old_jobs(env: Env, count: int) -> None:
    """Finished jobs beyond those that are kept."""
    for _ in range(NEWEST_STREAMED + count):
        env.queue.enqueue("other", {}, Lane.LONG)
        job = env.queue.claim(Lane.LONG, "test")
        assert job is not None
        env.queue.finish(job)


class Watched(threading.Event):
    """Notes how long each wait for it was to be, and waits for none of them."""

    def __init__(self) -> None:
        super().__init__()
        self.waits: list[float | None] = []

    def wait(self, timeout: float | None = None) -> bool:
        self.waits.append(timeout)
        return self.is_set()


def test_one_tidy_up_removes_only_so_many_and_the_next_goes_on(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    old_jobs(env, 10)
    monkeypatch.setattr("tankobox.application.jobs._DROPPED_AT_ONCE", 3)
    monkeypatch.setattr("tankobox.application.jobs._BATCHES_AT_ONCE", 2)
    stopping = Watched()

    assert env.queue.prune(stopping) == 6
    assert jobs_kept(env) == NEWEST_STREAMED + 4
    # A gap between the batches lets whatever else is waiting to write go first.
    assert [wait for wait in stopping.waits if wait] == [0.1]
    assert env.queue.prune(stopping) == 4
    assert jobs_kept(env) == NEWEST_STREAMED


def test_tidying_stops_when_the_worker_is_stopping(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    old_jobs(env, 10)
    monkeypatch.setattr("tankobox.application.jobs._DROPPED_AT_ONCE", 3)
    stopping = Watched()
    drop = SqliteJobs.drop_finished

    def stop_during_the_first(jobs: SqliteJobs, keep: int, spare: int, limit: int) -> int:
        stopping.set()
        return drop(jobs, keep, spare, limit)

    monkeypatch.setattr(SqliteJobs, "drop_finished", stop_during_the_first)

    assert env.queue.prune(stopping) == 3
    assert env.queue.prune(stopping) == 0


def test_a_job_told_to_stop_tidies_no_jobs(env: Env) -> None:
    old_jobs(env, 5)
    env.queue.enqueue("scan", {}, Lane.SCAN)
    job = env.queue.claim(Lane.SCAN, "test")
    assert job is not None
    stopping = threading.Event()
    stopping.set()

    JobContext(env.queue, job, stopping).prune_jobs()

    assert jobs_kept(env) == NEWEST_STREAMED + 6
