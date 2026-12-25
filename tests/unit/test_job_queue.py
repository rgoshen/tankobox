"""The job queue's rules, with the database kept in memory.

What depends on SQLite, and every race, is tested in ``integration/test_jobs.py``.
"""

import threading
from datetime import UTC, datetime, timedelta

import pytest

from memory_uow import MemoryUnitOfWork
from tankobox.application.jobs import (
    MAX_ATTEMPTS,
    Job,
    JobContext,
    JobQueue,
    JobState,
    JobStopped,
    Lane,
)
from tankobox.application.ports.unit_of_work import DatabaseBusy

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
def uow() -> MemoryUnitOfWork:
    return MemoryUnitOfWork()


@pytest.fixture
def queue(uow: MemoryUnitOfWork, clock: Clock) -> JobQueue:
    return JobQueue(uow, clock=clock)


def claim(queue: JobQueue, lane: Lane = Lane.SCAN) -> Job:
    job = queue.claim(lane, "w")
    assert job is not None
    return job


def get(queue: JobQueue, job_id: int) -> Job:
    job = queue.get(job_id)
    assert job is not None
    return job


def context(queue: JobQueue, stopping: threading.Event | None = None) -> tuple[JobContext, int]:
    job_id = queue.enqueue("scan", {}, Lane.SCAN)
    made = JobContext(queue, claim(queue), stopping or threading.Event(), retry_wait=0.001)
    return made, job_id


def test_a_key_that_is_waiting_is_not_queued_twice(queue: JobQueue) -> None:
    first = queue.enqueue("scan", {}, Lane.SCAN, "scan:1")
    assert queue.enqueue("scan", {}, Lane.SCAN, "scan:1") == first
    claim(queue)
    assert queue.enqueue("scan", {}, Lane.SCAN, "scan:1") != first


def test_only_the_newest_queued_jobs_are_kept(queue: JobQueue) -> None:
    ids = [queue.enqueue("cover", {}, Lane.INTERACTIVE, keep_newest=2) for _ in range(3)]

    assert [queue.get(job_id) is not None for job_id in ids] == [False, True, True]


def test_queueing_in_a_transaction_is_undone_with_it(
    queue: JobQueue, uow: MemoryUnitOfWork
) -> None:
    ids: list[int] = []
    with pytest.raises(KeyError), uow.write() as repos:
        ids.append(queue.enqueue_in(repos, "scan", {}, Lane.SCAN))
        raise KeyError

    assert queue.get(ids[0]) is None


def test_a_job_ends_done_or_with_errors(queue: JobQueue) -> None:
    clean, dirty = queue.enqueue("scan", {}, Lane.SCAN), queue.enqueue("scan", {}, Lane.SCAN)
    queue.finish(claim(queue))
    job = claim(queue)
    queue.item_failed(job, "a.cbz", "damaged")
    queue.finish(job)

    assert get(queue, clean).state is JobState.DONE
    assert get(queue, dirty).state is JobState.DONE_WITH_ERRORS


def test_retrying_forgets_what_failed(queue: JobQueue) -> None:
    job_id = queue.enqueue("scan", {}, Lane.SCAN)
    job = claim(queue)
    assert not queue.retry_failed(job_id)
    queue.item_failed(job, "a.cbz", "damaged")
    queue.finish(job)

    assert queue.retry_failed(job_id)
    assert queue.failures(job_id) == []
    assert get(queue, job_id).state is JobState.QUEUED


def test_text_the_database_would_refuse_is_escaped(queue: JobQueue) -> None:
    job_id = queue.enqueue("scan", {}, Lane.SCAN)
    job = claim(queue)
    queue.progress(job, 1, 2, "caf\udce9")
    queue.item_failed(job, "caf\udce9", "no caf\udce9")
    assert get(queue, job_id).message == "caf\\udce9"
    assert queue.failures(job_id) == [("caf\\udce9", "no caf\\udce9")]
    queue.fail(job, "caf\udce9 broke")
    assert get(queue, job_id).message == "caf\\udce9 broke"


def test_a_stale_job_is_queued_again_until_it_has_stopped_too_often(
    queue: JobQueue, clock: Clock, caplog: pytest.LogCaptureFixture
) -> None:
    job_id = queue.enqueue("scan", {}, Lane.SCAN)
    for attempt in range(1, MAX_ATTEMPTS + 1):
        claim(queue)
        clock.advance(61)
        assert queue.recover_stale(STALE) == 1
        expected = JobState.FAILED if attempt == MAX_ATTEMPTS else JobState.QUEUED
        assert get(queue, job_id).state is expected

    assert get(queue, job_id).message == (
        "This job stopped unexpectedly 3 times, so it was not tried again."
    )
    assert f"job {job_id} (scan) stopped reporting" in caplog.messages


@pytest.mark.parametrize("seconds", [61, -61])
def test_the_worker_is_alive_only_near_its_last_heartbeat(
    queue: JobQueue, clock: Clock, seconds: int
) -> None:
    assert not queue.worker_is_alive()
    queue.worker_heartbeat()
    assert queue.worker_is_alive()
    clock.advance(seconds)
    assert not queue.worker_is_alive()


def test_progress_a_busy_database_refuses_is_written_later(
    queue: JobQueue, uow: MemoryUnitOfWork
) -> None:
    reporting, job_id = context(queue)

    with uow.write():
        reporting.progress(1, 1)
        # The end of a job must hear of it, or the last progress would be lost.
        with pytest.raises(DatabaseBusy):
            reporting.flush_last()
    reporting.flush_last()

    assert get(queue, job_id).done == 1


def test_a_failure_to_record_waits_for_a_busy_database(
    queue: JobQueue, uow: MemoryUnitOfWork
) -> None:
    writer = uow.write()

    class ReleasedOnWait(threading.Event):
        """The other writer finishes while the job waits."""

        def wait(self, timeout: float | None = None) -> bool:
            writer.__exit__(None, None, None)
            return False

    reporting, job_id = context(queue, ReleasedOnWait())
    writer.__enter__()

    reporting.item_failed("a.cbz", "damaged")

    assert queue.failures(job_id) == [("a.cbz", "damaged")]


def test_stopping_ends_the_wait_for_a_busy_database(queue: JobQueue, uow: MemoryUnitOfWork) -> None:
    stopping = threading.Event()
    reporting, _ = context(queue, stopping)
    stopping.set()

    with uow.write(), pytest.raises(JobStopped):
        reporting.item_failed("a.cbz", "damaged")


def test_a_cancelled_job_is_told_inside_and_outside_a_transaction(
    queue: JobQueue, uow: MemoryUnitOfWork
) -> None:
    reporting, job_id = context(queue)
    with uow.write() as repos:
        reporting.raise_if_cancelled_in(repos)

    assert queue.cancel(job_id)

    with pytest.raises(JobStopped):
        reporting.raise_if_cancelled()
    with pytest.raises(JobStopped), uow.write() as repos:
        reporting.raise_if_cancelled_in(repos)
