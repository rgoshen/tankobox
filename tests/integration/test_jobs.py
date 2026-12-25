"""The job queue and the worker that runs it."""

import os
import signal
import sqlite3
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, event, inspect
from sqlalchemy.exc import OperationalError

from tankobox.application.jobs import (
    Job,
    JobContext,
    JobQueue,
    JobState,
    JobStopped,
    Lane,
)
from tankobox.application.ports.unit_of_work import DatabaseBusy
from tankobox.config import Settings
from tankobox.infrastructure.db import make_engine, session_factory, upgrade
from tankobox.infrastructure.unit_of_work import SqliteUnitOfWork
from tankobox.worker.main import Handler, Worker, run

STALE = timedelta(seconds=60)


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2030, 1, 1, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def queue(engine: Engine, clock: Clock) -> JobQueue:
    upgrade(engine)
    return JobQueue(SqliteUnitOfWork(session_factory(engine)), clock=clock)


StartWorker = Callable[..., Worker]


@pytest.fixture
def worker(queue: JobQueue) -> Iterator[StartWorker]:
    """Starts a quick-polling worker, which is stopped at the end of the test."""
    started: list[Worker] = []

    def start(handlers: dict[str, Handler], **options: Any) -> Worker:
        options.setdefault("poll", 0.01)
        worker = Worker(queue, handlers, **options)
        started.append(worker)
        worker.start()
        return worker

    yield start
    for running in started:
        running.stop(timeout=5)


def get(queue: JobQueue, job_id: int) -> Job:
    job = queue.get(job_id)
    assert job is not None
    return job


def claim(queue: JobQueue, lane: Lane = Lane.SCAN, worker_id: str = "w") -> Job:
    job = queue.claim(lane, worker_id)
    assert job is not None
    return job


def wait_until(condition: Callable[[], bool], timeout: float = 5) -> None:
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "timed out"
        time.sleep(0.005)


def wait_for_state(queue: JobQueue, job_id: int, state: JobState) -> None:
    wait_until(lambda: get(queue, job_id).state is state)


# Queue


def test_claims_are_oldest_first_within_a_lane(queue: JobQueue) -> None:
    queue.enqueue("scan", {}, Lane.LONG)
    first = queue.enqueue("scan", {"n": 1}, Lane.SCAN)
    second = queue.enqueue("scan", {"n": 2}, Lane.SCAN)

    job = claim(queue)
    assert (job.id, job.kind, job.payload, job.lane) == (first, "scan", {"n": 1}, Lane.SCAN)
    assert (job.state, job.worker_id, job.attempts) == (JobState.RUNNING, "w", 1)
    assert claim(queue).id == second
    assert queue.claim(Lane.SCAN, "w") is None


def test_two_workers_never_claim_the_same_job(queue: JobQueue) -> None:
    ids = {queue.enqueue("scan", {}, Lane.SCAN) for _ in range(50)}
    barrier = threading.Barrier(4)

    def drain(worker_id: str) -> list[int]:
        barrier.wait()
        claimed = []
        while job := queue.claim(Lane.SCAN, worker_id):
            claimed.append(job.id)
        return claimed

    with ThreadPoolExecutor(4) as pool:
        claimed = [job_id for batch in pool.map(drain, "abcd") for job_id in batch]

    assert len(claimed) == 50
    assert set(claimed) == ids


CLAIMER = """
import sys
from pathlib import Path
from tankobox.application.jobs import JobQueue, Lane
from tankobox.infrastructure.db import make_engine, session_factory
from tankobox.infrastructure.unit_of_work import SqliteUnitOfWork

queue = JobQueue(SqliteUnitOfWork(session_factory(make_engine(Path(sys.argv[1])))))
print("ready", flush=True)
sys.stdin.readline()
while job := queue.claim(Lane.SCAN, sys.argv[2]):
    print(job.id, flush=True)
"""


def test_two_processes_never_claim_the_same_job(queue: JobQueue, tmp_path: Path) -> None:
    ids = {queue.enqueue("scan", {}, Lane.SCAN) for _ in range(100)}
    database = str(tmp_path / "tankobox.db")

    outputs = together([CLAIMER, database, "a"], [CLAIMER, database, "b"])

    claimed = [int(line) for output in outputs for line in output.split()]
    assert len(claimed) == 100
    assert set(claimed) == ids


def together(*commands: list[str]) -> list[str]:
    """Runs scripts in processes that start their work together, and returns their output.

    Each command is a script and its arguments. A script prints "ready", then reads a line
    before it begins.
    """
    processes = [
        subprocess.Popen(
            [sys.executable, "-c", *command],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        for command in commands
    ]
    for process in processes:
        assert process.stdout is not None
        assert process.stdout.readline() == "ready\n"
    for process in processes:
        assert process.stdin is not None
        process.stdin.write("go\n")
        process.stdin.flush()
    outputs = [process.communicate(timeout=30)[0] for process in processes]
    assert [process.returncode for process in processes] == [0] * len(processes)
    return outputs


# Claims with a clock an hour behind, so every claim it makes can be taken back at once.
FINISHER = """
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from tankobox.application.jobs import JobQueue, JobState, Lane
from tankobox.infrastructure.db import make_engine, session_factory
from tankobox.infrastructure.unit_of_work import SqliteUnitOfWork

queue = JobQueue(
    SqliteUnitOfWork(session_factory(make_engine(Path(sys.argv[1])))),
    clock=lambda: datetime.now(UTC) - timedelta(hours=1),
)
print("ready", flush=True)
sys.stdin.readline()
while job := queue.claim(Lane.SCAN, "finisher"):
    queue.finish(job)
    print(job.id, int(queue.get(job.id).state is JobState.DONE), flush=True)
"""

RECOVERER = """
import sys, time
from datetime import timedelta
from pathlib import Path
from sqlalchemy import text
from tankobox.application.jobs import JobQueue
from tankobox.infrastructure.db import make_engine, session_factory
from tankobox.infrastructure.unit_of_work import SqliteUnitOfWork

engine = make_engine(Path(sys.argv[1]))
queue = JobQueue(SqliteUnitOfWork(session_factory(engine)))
unfinished = text("SELECT count(*) FROM job WHERE state IN ('queued', 'running')")
print("ready", flush=True)
sys.stdin.readline()
recovered = 0
while True:
    recovered += queue.recover_stale(timedelta(seconds=60))
    with engine.connect() as connection:
        if not connection.execute(unfinished).scalar():
            break
    time.sleep(0.001)
print(recovered)
"""


def test_recovery_and_finishing_in_two_processes_do_not_undo_each_other(
    queue: JobQueue, tmp_path: Path
) -> None:
    ids = [queue.enqueue("scan", {}, Lane.SCAN) for _ in range(200)]
    database = str(tmp_path / "tankobox.db")

    finished, count = together([FINISHER, database], [RECOVERER, database])
    recovered = int(count)

    done: set[int] = set()
    for line in finished.splitlines():
        job_id, is_done = map(int, line.split())
        assert job_id not in done, "a finished job was run again"
        if is_done:
            done.add(job_id)
    jobs = [get(queue, job_id) for job_id in ids]
    assert {job.state for job in jobs} <= {JobState.DONE, JobState.FAILED}
    assert done == {job.id for job in jobs if job.state is JobState.DONE}
    # Each recovery took back exactly one claim.
    assert recovered == sum(job.attempts - (job.state is JobState.DONE) for job in jobs)


def test_same_dedupe_key_returns_the_waiting_job(queue: JobQueue) -> None:
    first = queue.enqueue("scan", {}, Lane.SCAN, dedupe_key="scan:1")
    assert queue.enqueue("scan", {}, Lane.SCAN, dedupe_key="scan:1") == first
    assert queue.enqueue("scan", {}, Lane.SCAN, dedupe_key="scan:2") != first
    assert queue.enqueue("scan", {}, Lane.SCAN) != queue.enqueue("scan", {}, Lane.SCAN)


def test_only_the_newest_queued_jobs_of_a_kind_are_kept(queue: JobQueue) -> None:
    other = queue.enqueue("scan", {}, Lane.INTERACTIVE)
    running = queue.enqueue("cover", {}, Lane.LONG)
    claim(queue, Lane.LONG)

    ids = [queue.enqueue("cover", {}, Lane.INTERACTIVE, keep_newest=2) for _ in range(4)]

    assert [queue.get(job_id) is not None for job_id in ids] == [False, False, True, True]
    assert queue.get(other) is not None
    assert queue.get(running) is not None


def test_a_running_job_does_not_absorb_new_work(queue: JobQueue) -> None:
    first = queue.enqueue("scan", {}, Lane.SCAN, dedupe_key="scan:1")
    claim(queue)
    second = queue.enqueue("scan", {}, Lane.SCAN, dedupe_key="scan:1")
    assert second != first
    assert queue.enqueue("scan", {}, Lane.SCAN, dedupe_key="scan:1") == second


def test_the_same_key_queued_at_once_gives_one_job(queue: JobQueue) -> None:
    barrier = threading.Barrier(8)

    def add(_: int) -> int:
        barrier.wait()
        return queue.enqueue("scan", {}, Lane.SCAN, dedupe_key="scan:1")

    with ThreadPoolExecutor(8) as pool:
        assert len(set(pool.map(add, range(8)))) == 1


def test_stale_running_job_is_requeued(queue: JobQueue, clock: Clock) -> None:
    job_id = queue.enqueue("scan", {}, Lane.SCAN)
    job = claim(queue)
    queue.progress(job, 3, 9, "page")

    clock.advance(50)
    assert queue.recover_stale(STALE) == 0
    queue.heartbeat(job)
    clock.advance(50)
    assert queue.recover_stale(STALE) == 0
    clock.advance(11)
    assert queue.recover_stale(STALE) == 1

    recovered = get(queue, job_id)
    assert (recovered.state, recovered.worker_id) == (JobState.QUEUED, None)
    assert (recovered.done, recovered.total, recovered.message) == (0, 0, "")
    assert claim(queue).attempts == 2


def test_job_that_kills_the_worker_three_times_fails(queue: JobQueue, clock: Clock) -> None:
    job_id = queue.enqueue("scan", {}, Lane.SCAN)
    for expected in (JobState.QUEUED, JobState.QUEUED, JobState.FAILED):
        claim(queue)
        clock.advance(61)
        assert queue.recover_stale(STALE) == 1
        assert get(queue, job_id).state is expected

    assert "3 times" in get(queue, job_id).message
    assert queue.claim(Lane.SCAN, "w") is None


def test_clean_releases_do_not_count_as_kills(queue: JobQueue, clock: Clock) -> None:
    job_id = queue.enqueue("scan", {}, Lane.SCAN)
    for _ in range(5):
        queue.release(claim(queue))

    job = get(queue, job_id)
    assert (job.state, job.attempts, job.worker_id) == (JobState.QUEUED, 0, None)


@pytest.mark.parametrize("new_worker", ["w", "other"])
def test_an_old_claim_can_no_longer_write(queue: JobQueue, clock: Clock, new_worker: str) -> None:
    job_id = queue.enqueue("scan", {}, Lane.SCAN)
    old = claim(queue)
    clock.advance(61)
    queue.recover_stale(STALE)
    claim(queue, worker_id=new_worker)

    queue.progress(old, 5, 5, "old")
    queue.item_failed(old, "a.cbz", "old")
    queue.finish(old)
    queue.fail(old, "old")
    queue.release(old)
    assert not queue.is_running(old)

    job = get(queue, job_id)
    assert (job.state, job.done, job.message, job.attempts) == (JobState.RUNNING, 0, "", 2)
    assert queue.failures(job_id) == []
    clock.advance(59)
    queue.heartbeat(old)
    clock.advance(2)
    assert queue.recover_stale(STALE) == 1


@pytest.mark.parametrize("state", [JobState.QUEUED, JobState.WAITING])
def test_cancelling_a_job_that_has_not_started(
    queue: JobQueue, engine: Engine, state: JobState
) -> None:
    job_id = queue.enqueue("scan", {}, Lane.SCAN)
    with engine.begin() as connection:
        connection.exec_driver_sql("UPDATE job SET state = ?", (state.value,))

    queue.cancel(job_id)

    assert get(queue, job_id).state is JobState.CANCELLED
    assert queue.claim(Lane.SCAN, "w") is None


def test_cancelling_a_finished_job_does_nothing(queue: JobQueue) -> None:
    job_id = queue.enqueue("scan", {}, Lane.SCAN)
    queue.finish(claim(queue))

    queue.cancel(job_id)

    assert get(queue, job_id).state is JobState.DONE


@pytest.mark.parametrize("outcome", [JobState.DONE_WITH_ERRORS, JobState.FAILED])
def test_retry_queues_a_job_with_failures_again(queue: JobQueue, outcome: JobState) -> None:
    job_id = queue.enqueue("scan", {"library_id": 1}, Lane.SCAN)
    job = claim(queue)
    queue.progress(job, 2, 2, "done")
    queue.item_failed(job, "a.cbz", "damaged")
    if outcome is JobState.FAILED:
        queue.fail(job, "broke")
    else:
        queue.finish(job)
    assert get(queue, job_id).state is outcome

    queue.retry_failed(job_id)

    retried = get(queue, job_id)
    assert (retried.state, retried.attempts, retried.message) == (JobState.QUEUED, 0, "")
    assert (retried.done, retried.total, retried.payload) == (0, 0, {"library_id": 1})
    assert queue.failures(job_id) == []
    assert claim(queue).id == job_id


@pytest.mark.parametrize("state", [JobState.DONE, JobState.CANCELLED, JobState.RUNNING])
def test_only_a_job_with_failures_can_be_retried(queue: JobQueue, state: JobState) -> None:
    job_id = queue.enqueue("scan", {}, Lane.SCAN)
    job = claim(queue)
    if state is JobState.DONE:
        queue.finish(job)
    elif state is JobState.CANCELLED:
        queue.cancel(job_id)

    queue.retry_failed(job_id)

    assert get(queue, job_id).state is state


def test_an_item_that_fails_again_is_listed_once(queue: JobQueue) -> None:
    job_id = queue.enqueue("scan", {}, Lane.SCAN)
    job = claim(queue)
    queue.item_failed(job, "a.cbz", "first")
    queue.item_failed(job, "a.cbz", "second")

    assert queue.failures(job_id) == [("a.cbz", "second")]


def test_an_unknown_job_is_none(queue: JobQueue) -> None:
    assert queue.get(99) is None


def test_worker_is_alive_while_its_heartbeat_is_recent(queue: JobQueue, clock: Clock) -> None:
    assert not queue.worker_is_alive()
    queue.worker_heartbeat()
    clock.advance(59)
    assert queue.worker_is_alive()
    assert not queue.worker_is_alive(max_age=timedelta(seconds=30))
    clock.advance(2)
    assert not queue.worker_is_alive()
    queue.worker_heartbeat()
    assert queue.worker_is_alive()


def test_job_indexes_exist(queue: JobQueue, engine: Engine) -> None:
    inspector = inspect(engine)
    columns = {
        tuple(index["column_names"])
        for table in ("job", "job_item")
        for index in inspector.get_indexes(table)
    }
    assert {("lane", "state"), ("dedupe_key",), ("job_id",)} <= columns


# Progress


def test_progress_is_throttled_but_the_last_values_are_written(queue: JobQueue) -> None:
    job_id = queue.enqueue("scan", {}, Lane.SCAN)
    seconds = [0.0]
    context = JobContext(queue, claim(queue), threading.Event(), monotonic=lambda: seconds[0])

    context.progress(1, 10, "one")
    assert get(queue, job_id).done == 1
    context.progress(2, 10, "two")
    assert get(queue, job_id).done == 1
    seconds[0] = 1.0
    context.progress(3, 10, "three")
    assert get(queue, job_id).done == 3
    context.progress(4, 10, "four")
    context.flush()
    job = get(queue, job_id)
    assert (job.done, job.total, job.message) == (4, 10, "four")
    context.progress(10, 10, "all")
    assert get(queue, job_id).done == 10


def locked() -> DatabaseBusy:
    return DatabaseBusy()


def fail_first(monkeypatch: pytest.MonkeyPatch, queue: JobQueue, name: str, times: int = 2) -> None:
    """Makes a queue method find the database locked the first few times."""
    real = getattr(queue, name)
    left = [times]

    def flaky(*args: Any) -> Any:
        if left[0]:
            left[0] -= 1
            raise locked()
        return real(*args)

    monkeypatch.setattr(queue, name, flaky)


def test_a_locked_database_does_not_lose_progress_or_failures(
    queue: JobQueue, monkeypatch: pytest.MonkeyPatch
) -> None:
    job_id = queue.enqueue("scan", {}, Lane.SCAN)
    context = JobContext(queue, claim(queue), threading.Event(), retry_wait=0.001)
    fail_first(monkeypatch, queue, "progress", times=1)
    fail_first(monkeypatch, queue, "item_failed")

    context.progress(1, 2)
    context.item_failed("a.cbz", "damaged")
    context.flush()

    assert get(queue, job_id).done == 1
    assert queue.failures(job_id) == [("a.cbz", "damaged")]


def test_other_database_errors_are_not_retried(
    queue: JobQueue, monkeypatch: pytest.MonkeyPatch
) -> None:
    queue.enqueue("scan", {}, Lane.SCAN)
    context = JobContext(queue, claim(queue), threading.Event())

    def broken(*args: Any) -> None:
        raise OperationalError("", {}, Exception("disk I/O error"))

    monkeypatch.setattr(queue, "item_failed", broken)
    with pytest.raises(OperationalError):
        context.item_failed("a.cbz", "damaged")


def test_stopping_ends_the_wait_for_a_locked_database(
    queue: JobQueue, monkeypatch: pytest.MonkeyPatch
) -> None:
    queue.enqueue("scan", {}, Lane.SCAN)
    stopping = threading.Event()
    stopping.set()
    context = JobContext(queue, claim(queue), stopping)
    fail_first(monkeypatch, queue, "item_failed", times=100)

    with pytest.raises(JobStopped):
        context.item_failed("a.cbz", "damaged")


# Worker


def test_a_job_runs_and_is_done(queue: JobQueue, worker: StartWorker) -> None:
    seen: list[dict[str, Any]] = []

    def handle(context: JobContext, payload: dict[str, Any]) -> None:
        seen.append(payload)
        context.progress(1, 3)
        context.progress(2, 3, "nearly")

    job_id = queue.enqueue("scan", {"library_id": 1}, Lane.SCAN)
    worker({"scan": handle})
    wait_for_state(queue, job_id, JobState.DONE)

    assert seen == [{"library_id": 1}]
    job = get(queue, job_id)
    assert (job.done, job.total, job.message) == (2, 3, "nearly")


def test_long_job_does_not_block_interactive_lane(queue: JobQueue, worker: StartWorker) -> None:
    release = threading.Event()
    slow = queue.enqueue("slow", {}, Lane.LONG)
    worker({"slow": lambda c, p: release.wait(10), "thumbnail": lambda c, p: None})
    wait_for_state(queue, slow, JobState.RUNNING)

    quick = queue.enqueue("thumbnail", {}, Lane.INTERACTIVE)
    wait_for_state(queue, quick, JobState.DONE)

    assert get(queue, slow).state is JobState.RUNNING
    release.set()
    wait_for_state(queue, slow, JobState.DONE)


def test_failed_item_gives_done_with_errors(queue: JobQueue, worker: StartWorker) -> None:
    def handle(context: JobContext, payload: dict[str, Any]) -> None:
        context.item_failed("broken.cbz", "not a ZIP file")

    job_id = queue.enqueue("scan", {}, Lane.SCAN)
    worker({"scan": handle})
    wait_for_state(queue, job_id, JobState.DONE_WITH_ERRORS)

    assert queue.failures(job_id) == [("broken.cbz", "not a ZIP file")]


def test_cancel_stops_between_items(queue: JobQueue, worker: StartWorker) -> None:
    ran: list[int] = []
    first_done, cancelled, ended = threading.Event(), threading.Event(), threading.Event()

    def handle(context: JobContext, payload: dict[str, Any]) -> None:
        try:
            for item in range(3):
                context.raise_if_cancelled()
                ran.append(item)
                context.progress(item + 1, 3)
                first_done.set()
                assert cancelled.wait(5)
        finally:
            ended.set()

    job_id = queue.enqueue("scan", {}, Lane.SCAN)
    worker({"scan": handle})
    assert first_done.wait(5)
    queue.cancel(job_id)
    cancelled.set()
    assert ended.wait(5)

    assert ran == [0]
    assert get(queue, job_id).state is JobState.CANCELLED


def test_a_cancelled_job_stays_cancelled_if_the_handler_finishes(
    queue: JobQueue, worker: StartWorker
) -> None:
    started, cancelled = threading.Event(), threading.Event()

    def handle(context: JobContext, payload: dict[str, Any]) -> None:
        started.set()
        assert cancelled.wait(5)

    job_id = queue.enqueue("scan", {}, Lane.SCAN)
    running = worker({"scan": handle})
    assert started.wait(5)
    queue.cancel(job_id)
    cancelled.set()
    running.stop(timeout=5)

    assert get(queue, job_id).state is JobState.CANCELLED


def test_a_handler_error_fails_the_job_and_the_lane_carries_on(
    queue: JobQueue, worker: StartWorker, caplog: pytest.LogCaptureFixture
) -> None:
    def explode(context: JobContext, payload: dict[str, Any]) -> None:
        context.progress(1, 2)
        context.progress(2, 3)
        raise ValueError("internal detail")

    bad = queue.enqueue("explode", {}, Lane.SCAN)
    good = queue.enqueue("fine", {}, Lane.SCAN)
    worker({"explode": explode, "fine": lambda c, p: None})
    wait_for_state(queue, good, JobState.DONE)

    job = get(queue, bad)
    assert (job.state, job.done, job.total) == (JobState.FAILED, 2, 3)
    assert job.message and "internal detail" not in job.message
    assert "internal detail" in caplog.text
    assert "Traceback" in caplog.text


def test_a_job_of_an_unknown_kind_fails(queue: JobQueue, worker: StartWorker) -> None:
    job_id = queue.enqueue("nonsense", {}, Lane.SCAN)
    worker({})
    wait_for_state(queue, job_id, JobState.FAILED)

    assert get(queue, job_id).message


def test_a_locked_database_does_not_stop_a_lane(
    queue: JobQueue, worker: StartWorker, monkeypatch: pytest.MonkeyPatch
) -> None:
    fail_first(monkeypatch, queue, "claim", times=6)
    fail_first(monkeypatch, queue, "finish")
    fail_first(monkeypatch, queue, "worker_heartbeat", times=1)

    job_id = queue.enqueue("scan", {}, Lane.SCAN)
    worker({"scan": lambda c, p: None})

    wait_for_state(queue, job_id, JobState.DONE)


def test_the_worker_keeps_a_slow_job_and_itself_alive(
    queue: JobQueue, clock: Clock, worker: StartWorker
) -> None:
    started, release = threading.Event(), threading.Event()

    def handle(context: JobContext, payload: dict[str, Any]) -> None:
        started.set()
        assert release.wait(10)

    job_id = queue.enqueue("scan", {}, Lane.SCAN)
    worker({"scan": handle}, heartbeat=0.01)
    assert started.wait(5)

    clock.advance(3600)
    wait_until(queue.worker_is_alive)
    time.sleep(0.05)  # several beats, each of which also looks for stale jobs
    job = get(queue, job_id)
    assert (job.state, job.attempts) == (JobState.RUNNING, 1)
    release.set()
    wait_for_state(queue, job_id, JobState.DONE)


def test_a_stale_job_is_picked_up_when_the_worker_starts(
    queue: JobQueue, clock: Clock, worker: StartWorker
) -> None:
    job_id = queue.enqueue("scan", {}, Lane.SCAN)
    claim(queue, worker_id="dead")
    clock.advance(61)

    worker({"scan": lambda c, p: None})

    wait_for_state(queue, job_id, JobState.DONE)


def test_stopping_requeues_a_running_job(queue: JobQueue, worker: StartWorker) -> None:
    started = threading.Event()

    def handle(context: JobContext, payload: dict[str, Any]) -> None:
        context.item_failed("a.cbz", "damaged")
        started.set()
        while True:
            context.raise_if_cancelled()
            time.sleep(0.005)

    job_id = queue.enqueue("scan", {}, Lane.SCAN)
    running = worker({"scan": handle})
    assert started.wait(5)
    running.stop(timeout=5)

    job = get(queue, job_id)
    assert (job.state, job.attempts, job.worker_id) == (JobState.QUEUED, 0, None)
    assert queue.failures(job_id) == [("a.cbz", "damaged")]


def test_stopping_requeues_a_job_that_never_checks(queue: JobQueue, worker: StartWorker) -> None:
    started, release, ended = threading.Event(), threading.Event(), threading.Event()

    def handle(context: JobContext, payload: dict[str, Any]) -> None:
        started.set()
        release.wait(10)
        context.progress(1, 1)
        ended.set()

    job_id = queue.enqueue("scan", {}, Lane.SCAN)
    running = worker({"scan": handle})
    assert started.wait(5)
    running.stop(timeout=0.05)

    job = get(queue, job_id)
    assert (job.state, job.attempts) == (JobState.QUEUED, 0)
    release.set()
    assert ended.wait(5)
    assert (get(queue, job_id).state, get(queue, job_id).done) == (JobState.QUEUED, 0)


def test_sigterm_stops_the_worker_cleanly(tmp_path: Path) -> None:
    settings = Settings(config_dir=tmp_path)
    engine = make_engine(settings.database_path)
    upgrade(engine)
    queue = JobQueue(SqliteUnitOfWork(session_factory(engine)))
    job_id = queue.enqueue("scan", {}, Lane.SCAN)
    before = signal.getsignal(signal.SIGTERM)

    def handle(context: JobContext, payload: dict[str, Any]) -> None:
        os.kill(os.getpid(), signal.SIGTERM)
        while True:
            context.raise_if_cancelled()
            time.sleep(0.005)

    run({"scan": handle}, settings)

    job = get(queue, job_id)
    assert (job.state, job.attempts) == (JobState.QUEUED, 0)
    assert signal.getsignal(signal.SIGTERM) == before
    engine.dispose()


# Names that are not valid text, and writes that fail for good

# Linux gives a filename that is not UTF-8 to Python with surrogates, which SQLite refuses.
BAD_NAME = "caf\udce9.cbz"


@pytest.mark.parametrize("fails", [False, True], ids=["returns", "raises"])
def test_a_message_that_is_not_valid_text_is_stored(
    queue: JobQueue, worker: StartWorker, fails: bool
) -> None:
    def handle(context: JobContext, payload: dict[str, Any]) -> None:
        context.progress(1, 3, "first")
        context.progress(2, 3, BAD_NAME)
        if fails:
            raise ValueError("broke")

    job_id = queue.enqueue("scan", {}, Lane.SCAN)
    worker({"scan": handle})
    wait_for_state(queue, job_id, JobState.FAILED if fails else JobState.DONE)

    job = get(queue, job_id)
    assert (job.done, job.attempts) == (2, 1)
    if not fails:
        assert job.message == "caf\\udce9.cbz"


def test_a_failed_item_with_a_name_that_is_not_valid_text_is_listed(
    queue: JobQueue, worker: StartWorker
) -> None:
    def handle(context: JobContext, payload: dict[str, Any]) -> None:
        context.item_failed(BAD_NAME, f"cannot read {BAD_NAME}")
        context.item_failed(BAD_NAME, f"cannot open {BAD_NAME}")

    job_id = queue.enqueue("scan", {}, Lane.SCAN)
    worker({"scan": handle})
    wait_for_state(queue, job_id, JobState.DONE_WITH_ERRORS)

    assert queue.failures(job_id) == [("caf\\udce9.cbz", "cannot open caf\\udce9.cbz")]


@pytest.mark.parametrize("fails", [False, True], ids=["returns", "raises"])
def test_progress_that_cannot_be_saved_does_not_stop_the_job_ending(
    queue: JobQueue,
    worker: StartWorker,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    fails: bool,
) -> None:
    def handle(context: JobContext, payload: dict[str, Any]) -> None:
        context.progress(1, 3)
        monkeypatch.setattr(queue, "progress", refuse)
        context.progress(2, 3)  # Held back, so only the final write tries it.
        if fails:
            raise ValueError("broke")

    def refuse(*args: Any) -> None:
        raise OperationalError("", {}, Exception("disk I/O error"))

    job_id = queue.enqueue("scan", {}, Lane.SCAN)
    worker({"scan": handle})
    wait_for_state(queue, job_id, JobState.FAILED if fails else JobState.DONE)

    assert get(queue, job_id).attempts == 1
    assert "could not be saved" in caplog.text


# A clock that moves, and handlers that hang


def test_a_worker_does_not_take_back_its_own_job(queue: JobQueue, clock: Clock) -> None:
    queue.enqueue("scan", {}, Lane.SCAN)
    queue.enqueue("scan", {}, Lane.LONG)
    mine = claim(queue)
    other = claim(queue, Lane.LONG, "other")
    clock.advance(61)

    assert queue.recover_stale(STALE, own=[mine]) == 1
    assert get(queue, mine.id).state is JobState.RUNNING
    assert get(queue, other.id).state is JobState.QUEUED


def test_a_worker_keeps_its_job_when_its_heartbeat_cannot_be_written(
    queue: JobQueue, clock: Clock, worker: StartWorker, monkeypatch: pytest.MonkeyPatch
) -> None:
    started, release = threading.Event(), threading.Event()
    looked: list[int] = []
    real = queue.recover_stale

    def recover(*args: Any, **kwargs: Any) -> int:
        looked.append(real(*args, **kwargs))
        return looked[-1]

    def refuse(job: Job) -> None:
        raise locked()

    def handle(context: JobContext, payload: dict[str, Any]) -> None:
        started.set()
        assert release.wait(10)

    monkeypatch.setattr(queue, "heartbeat", refuse)
    monkeypatch.setattr(queue, "recover_stale", recover)
    job_id = queue.enqueue("scan", {}, Lane.SCAN)
    worker({"scan": handle}, heartbeat=0.01)
    assert started.wait(5)

    clock.advance(3600)
    before = len(looked)
    wait_until(lambda: len(looked) >= before + 3)

    assert (get(queue, job_id).state, get(queue, job_id).attempts) == (JobState.RUNNING, 1)
    release.set()
    wait_for_state(queue, job_id, JobState.DONE)


def test_heartbeats_from_the_far_future_are_stale(queue: JobQueue, clock: Clock) -> None:
    job_id = queue.enqueue("scan", {}, Lane.SCAN)
    claim(queue)
    queue.worker_heartbeat()

    clock.advance(-59)
    assert queue.recover_stale(STALE) == 0
    assert queue.worker_is_alive()
    clock.advance(-2)
    assert not queue.worker_is_alive()
    assert queue.recover_stale(STALE) == 1
    assert get(queue, job_id).state is JobState.QUEUED


def test_a_cancelled_job_that_keeps_running_is_warned_about_once(
    queue: JobQueue, worker: StartWorker, caplog: pytest.LogCaptureFixture
) -> None:
    started, release = threading.Event(), threading.Event()

    def handle(context: JobContext, payload: dict[str, Any]) -> None:
        started.set()
        assert release.wait(10)

    def warnings() -> int:
        return caplog.text.count("cancelled but still running")

    job_id = queue.enqueue("scan", {}, Lane.SCAN)
    worker({"scan": handle}, heartbeat=0.01, cancel_grace=0.05)
    assert started.wait(5)
    time.sleep(0.1)
    assert warnings() == 0

    queue.cancel(job_id)
    wait_until(lambda: warnings() == 1)
    time.sleep(0.05)  # several more beats

    assert warnings() == 1
    release.set()


def test_the_worker_queues_scheduled_work_at_start_and_then_at_intervals(
    queue: JobQueue,
) -> None:
    ran = threading.Event()
    times: list[float] = []

    def schedule() -> None:
        times.append(time.monotonic())
        if len(times) == 3:
            ran.set()

    worker = Worker(queue, {}, heartbeat=0.02, poll=0.02, schedule=schedule, schedule_interval=0.2)
    worker.start()
    try:
        assert len(times) == 1
        assert ran.wait(5)
    finally:
        worker.stop()

    assert times[1] - times[0] >= 0.2
    assert times[2] - times[1] >= 0.2


def test_a_schedule_that_fails_is_tried_again_soon(queue: JobQueue) -> None:
    ran = threading.Event()
    calls = 0

    def schedule() -> None:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("the database is locked")
        ran.set()

    worker = Worker(queue, {}, heartbeat=0.02, poll=0.02, schedule=schedule)
    worker.start()
    try:
        assert ran.wait(5)
    finally:
        worker.stop()


def test_a_real_lock_holds_progress_back_until_the_end(
    queue: JobQueue, engine: Engine, tmp_path: Path
) -> None:
    def impatient(connection: Any, record: Any) -> None:
        connection.execute("PRAGMA busy_timeout=20")

    job_id = queue.enqueue("scan", {}, Lane.SCAN)
    context = JobContext(queue, claim(queue), threading.Event())
    event.listen(engine, "connect", impatient)
    engine.dispose()

    with closing(sqlite3.connect(tmp_path / "tankobox.db")) as other:
        other.execute("BEGIN IMMEDIATE")
        context.progress(1, 1)
        with pytest.raises(DatabaseBusy):
            context.flush_last()
    context.flush_last()

    assert get(queue, job_id).done == 1
