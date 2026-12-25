"""What the job repositories do, run against SQLite and the in-memory version.

Claims that race, and waiting for a lock, are tested on SQLite only, in ``test_jobs.py``.
"""

from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from tankobox.application.ports.jobs import (
    Job,
    JobRepositories,
    JobState,
    JobSummary,
    Lane,
    NewJob,
    StaleJob,
)
from tankobox.application.ports.libraries import LibraryRepositories, NewLibrary
from tankobox.application.ports.unit_of_work import UnitOfWork
from tankobox.domain.comic import LibraryType

NOW = datetime(2026, 1, 1, tzinfo=UTC)
MINUTE = timedelta(minutes=1)

Uow = UnitOfWork[JobRepositories]


def add(
    uow: Uow,
    kind: str = "scan",
    lane: Lane = Lane.SCAN,
    key: str | None = None,
    payload: dict[str, Any] | None = None,
) -> int:
    with uow.write() as repos:
        return repos.jobs.add(NewJob(kind, payload or {}, lane, key, NOW))


def claim(uow: Uow, lane: Lane = Lane.SCAN, worker_id: str = "w", at: datetime = NOW) -> Job:
    with uow.write() as repos:
        job = repos.jobs.claim_next(lane, worker_id, at)
    assert job is not None
    return job


def find(uow: Uow, job_id: int) -> Job:
    with uow.read() as repos:
        job = repos.jobs.find(job_id)
    assert job is not None
    return job


def summaries(uow: Uow, newest: int = 100, also: list[int] | None = None) -> list[JobSummary]:
    with uow.read() as repos:
        return repos.jobs.newest(newest, also)


@pytest.fixture
def add_library(uow: UnitOfWork[LibraryRepositories]) -> Callable[[str], int]:
    def add_one(name: str) -> int:
        with uow.write() as repos:
            return repos.libraries.add(NewLibrary(name, LibraryType.COMICS, name, True, None))

    return add_one


def test_a_job_is_added_queued_and_found(uow: Uow) -> None:
    job_id = add(uow, "cover", Lane.LONG, payload={"comic_id": 3})

    assert find(uow, job_id) == Job(
        job_id, "cover", {"comic_id": 3}, Lane.LONG, JobState.QUEUED, None, 0, 0, 0, ""
    )
    with uow.read() as repos:
        assert repos.jobs.find(job_id + 1) is None


def test_the_payload_that_is_kept_is_a_copy_as_json(uow: Uow) -> None:
    payload = {"ids": (1, 2)}
    job_id = add(uow, payload=payload)
    payload["ids"] = (3,)

    assert find(uow, job_id).payload == {"ids": [1, 2]}


def test_the_oldest_queued_job_of_the_lane_is_claimed(uow: Uow) -> None:
    add(uow, lane=Lane.LONG)
    first, second = add(uow), add(uow)

    job = claim(uow)

    assert (job.id, job.state, job.worker_id, job.attempts) == (first, JobState.RUNNING, "w", 1)
    assert claim(uow).id == second
    with uow.write() as repos:
        assert repos.jobs.claim_next(Lane.SCAN, "w", NOW) is None


def test_only_the_latest_claim_is_held(uow: Uow) -> None:
    add(uow)
    old = claim(uow)
    with uow.write() as repos:
        repos.jobs.release(old)
    new = claim(uow, worker_id="other")

    with uow.read() as repos:
        assert not repos.jobs.is_running(old)
        assert repos.jobs.is_running(new)


def test_an_outdated_claim_records_no_failed_item(uow: Uow) -> None:
    job_id = add(uow)
    old = claim(uow)
    with uow.write() as repos:
        repos.job_items.record(old, "a.cbz", "damaged")
        repos.jobs.release(old)
    new = claim(uow, worker_id="other")

    with uow.write() as repos:
        repos.job_items.record(old, "a.cbz", "late")
        repos.job_items.record(old, "b.cbz", "late")
    with uow.read() as repos:
        assert repos.job_items.of_job(job_id) == [("a.cbz", "damaged")]

    with uow.write() as repos:
        repos.job_items.record(new, "b.cbz", "damaged")
    with uow.read() as repos:
        assert repos.job_items.of_job(job_id) == [("a.cbz", "damaged"), ("b.cbz", "damaged")]


def test_releasing_queues_a_running_job_without_using_an_attempt(uow: Uow) -> None:
    job_id = add(uow)
    job = claim(uow)
    with uow.write() as repos:
        repos.jobs.record_progress(job, 1, 2, "half")
        repos.jobs.release(job)

    released = find(uow, job_id)
    assert (released.state, released.worker_id, released.attempts) == (JobState.QUEUED, None, 0)
    assert (released.done, released.total, released.message) == (0, 0, "")


def test_a_cancelled_job_still_records_progress_but_does_not_end(uow: Uow) -> None:
    job_id = add(uow)
    job = claim(uow)
    with uow.write() as repos:
        assert repos.jobs.cancel(job_id)
        assert not repos.jobs.cancel(job_id)
        repos.jobs.record_progress(job, 1, 2, "half")
        repos.jobs.end(job, JobState.DONE)
        repos.jobs.release(job)
        # The claim is still the job's, so it may still say what it could not do.
        repos.job_items.record(job, "a.cbz", "damaged")
        assert not repos.jobs.is_running(job)

    cancelled = find(uow, job_id)
    assert (cancelled.state, cancelled.done, cancelled.message) == (JobState.CANCELLED, 1, "half")


@pytest.mark.parametrize("message", [None, "broke"])
def test_a_running_job_ends(uow: Uow, message: str | None) -> None:
    job_id = add(uow)
    job = claim(uow)
    with uow.write() as repos:
        repos.jobs.record_progress(job, 1, 2, "half")
        repos.jobs.end(job, JobState.FAILED, message)

    ended = find(uow, job_id)
    assert (ended.state, ended.message) == (JobState.FAILED, message or "half")


def test_an_ended_job_records_no_progress(uow: Uow) -> None:
    job_id = add(uow)
    job = claim(uow)
    with uow.write() as repos:
        repos.jobs.end(job, JobState.DONE)
        repos.jobs.record_progress(job, 1, 2, "late")

    assert find(uow, job_id).done == 0


def test_the_oldest_waiting_job_with_a_key_is_found(uow: Uow) -> None:
    add(uow, key="a")
    claim(uow)
    first = add(uow, key="a")
    add(uow, key="a")

    with uow.read() as repos:
        assert repos.jobs.waiting("a") == first
        assert repos.jobs.waiting("b") is None


def test_the_oldest_queued_jobs_of_a_kind_are_dropped_with_their_failures(uow: Uow) -> None:
    running = add(uow, "cover", Lane.LONG)
    claim(uow, Lane.LONG)
    released = add(uow, "cover")
    job = claim(uow)
    with uow.write() as repos:
        repos.job_items.record(job, "a.cbz", "damaged")
        repos.jobs.release(job)
    other = add(uow, "scan")
    kept = [add(uow, "cover"), add(uow, "cover")]

    with uow.write() as repos:
        repos.jobs.drop_queued_beyond("cover", 2)

    assert [s.id for s in summaries(uow)] == [*reversed(kept), other, running]
    with uow.read() as repos:
        assert repos.job_items.of_job(released) == []


def test_the_newest_jobs_are_summarised_newest_first(uow: Uow) -> None:
    oldest = add(uow, payload={"library_id": 7, "secret": "x"})
    finished = add(uow, lane=Lane.LONG)
    with uow.write() as repos:
        repos.jobs.cancel(finished)
    newest = add(uow, "cover", Lane.LONG)
    job = claim(uow)
    with uow.write() as repos:
        repos.job_items.record(job, "a.cbz", "damaged")
        repos.job_items.record(job, "b.cbz", "damaged")

    assert [s.id for s in summaries(uow, 1)] == [newest]
    # Every unfinished one too, once anything else is asked for.
    assert [s.id for s in summaries(uow, 1, [])] == [newest, oldest]
    assert [s.id for s in summaries(uow, 1, [finished])] == [newest, finished, oldest]
    assert summaries(uow)[-1] == JobSummary(oldest, "scan", JobState.RUNNING, 0, 0, "", 7, NOW, 2)


def test_the_latest_scan_is_the_running_one_or_else_the_newest(
    uow: Uow, add_library: Callable[[str], int]
) -> None:
    busy, idle = add_library("busy"), add_library("idle")
    running = add(uow, payload={"library_id": busy})
    claim(uow)
    add(uow, payload={"library_id": busy})
    add(uow, payload={"library_id": idle})
    newest = add(uow, payload={"library_id": idle})
    add(uow, "cover", payload={"library_id": idle})
    add(uow, payload={"library_id": idle + 1})
    add(uow)

    with uow.read() as repos:
        assert [s.id for s in repos.jobs.latest_scans()] == [newest, running]


def test_cancelling_a_librarys_jobs_covers_those_that_could_run_or_be_retried(uow: Uow) -> None:
    mine = {"library_id": 1}
    done = add(uow, lane=Lane.LONG, payload=mine)
    failed = add(uow, lane=Lane.LONG, payload=mine)
    for state in (JobState.DONE, JobState.FAILED):
        job = claim(uow, Lane.LONG)
        with uow.write() as repos:
            repos.jobs.end(job, state)
    running = add(uow, payload=mine)
    claim(uow)
    queued = add(uow, payload=mine)
    other = add(uow, payload={"library_id": 2})

    with uow.write() as repos:
        repos.jobs.cancel_for_library(1)

    states = [find(uow, i).state for i in (done, failed, running, queued, other)]
    assert states == [
        JobState.DONE,
        JobState.CANCELLED,
        JobState.CANCELLED,
        JobState.CANCELLED,
        JobState.QUEUED,
    ]


@pytest.mark.parametrize("outcome", [JobState.FAILED, JobState.DONE_WITH_ERRORS])
def test_a_job_with_failures_is_queued_again(uow: Uow, outcome: JobState) -> None:
    job_id = add(uow)
    job = claim(uow)
    with uow.write() as repos:
        repos.jobs.record_progress(job, 2, 2, "done")
        repos.jobs.end(job, outcome)

    with uow.write() as repos:
        assert repos.jobs.requeue_failed(job_id)
        assert not repos.jobs.requeue_failed(job_id)
        assert not repos.jobs.requeue_failed(job_id + 1)

    again = find(uow, job_id)
    assert again == Job(job_id, "scan", {}, Lane.SCAN, JobState.QUEUED, None, 0, 0, 0, "")


def test_stale_jobs_lose_their_worker_and_are_queued_again_or_given_up(uow: Uow) -> None:
    old, ahead, fresh, mine, lost = (add(uow) for _ in range(5))
    claim(uow, at=NOW - 2 * MINUTE)
    claim(uow, at=NOW + 2 * MINUTE)
    claim(uow, at=NOW)
    own = claim(uow, at=NOW - 2 * MINUTE)
    job = claim(uow, at=NOW - 2 * MINUTE)
    with uow.write() as repos:
        repos.jobs.record_progress(job, 1, 2, "half")

    with uow.write() as repos:
        stale = repos.jobs.disown_stale(NOW - MINUTE, NOW + MINUTE, [own])
        repos.jobs.requeue_stale(old)
        repos.jobs.give_up_stale(lost, "gave up")

    assert stale == [
        StaleJob(old, "scan", 1),
        StaleJob(ahead, "scan", 1),
        StaleJob(lost, "scan", 1),
    ]
    assert find(uow, fresh).worker_id == "w"
    assert find(uow, mine).worker_id == "w"
    assert find(uow, ahead).worker_id is None
    assert find(uow, old) == Job(old, "scan", {}, Lane.SCAN, JobState.QUEUED, None, 1, 0, 0, "")
    assert find(uow, lost) == Job(
        lost, "scan", {}, Lane.SCAN, JobState.FAILED, None, 1, 1, 2, "gave up"
    )


def test_a_heartbeat_keeps_a_claim_from_going_stale(uow: Uow) -> None:
    add(uow)
    job = claim(uow, at=NOW - 2 * MINUTE)
    with uow.write() as repos:
        repos.jobs.heartbeat(job, NOW)
        assert repos.jobs.disown_stale(NOW - MINUTE, NOW + MINUTE, []) == []


def test_a_failed_item_is_listed_once_in_the_order_reported(uow: Uow) -> None:
    job_id, other = add(uow), add(uow)
    job, second = claim(uow), claim(uow)
    with uow.write() as repos:
        assert not repos.job_items.any(job_id)
        for item, reason in (("a", "first"), ("b", "second"), ("a", "third")):
            repos.job_items.record(job, item, reason)
        repos.job_items.record(second, "c", "fourth")

    with uow.read() as repos:
        assert repos.job_items.any(job_id)
        assert repos.job_items.of_job(job_id) == [("b", "second"), ("a", "third")]
        assert repos.job_items.first_of([job_id, other, other + 1], 1) == {
            job_id: [("b", "second")],
            other: [("c", "fourth")],
        }

    with uow.write() as repos:
        repos.job_items.clear(job_id)
        assert not repos.job_items.any(job_id)
        assert repos.job_items.any(other)


def test_an_unknown_job_takes_no_failed_item(uow: Uow) -> None:
    unknown = Job(99, "scan", {}, Lane.SCAN, JobState.RUNNING, "w", 1, 0, 0, "")
    with uow.write() as repos:
        repos.job_items.record(unknown, "a.cbz", "damaged")

    with uow.read() as repos:
        assert not repos.job_items.any(99)


def test_taking_back_an_unknown_stale_job_does_nothing(uow: Uow) -> None:
    with uow.write() as repos:
        repos.jobs.requeue_stale(99)
        repos.jobs.give_up_stale(99, "gave up")

    with uow.read() as repos:
        assert repos.jobs.find(99) is None


def test_the_workers_last_heartbeat_is_kept(uow: Uow) -> None:
    with uow.read() as repos:
        assert repos.worker.last_beat() is None

    for at in (NOW, NOW + MINUTE):
        with uow.write() as repos:
            repos.worker.beat(at)

    with uow.read() as repos:
        assert repos.worker.last_beat() == NOW + MINUTE


def ended(
    uow: Uow,
    state: JobState = JobState.DONE,
    kind: str = "scan",
    library_id: int | None = 1,
) -> int:
    """A job that has run and ended so."""
    job_id = add(uow, kind, payload={} if library_id is None else {"library_id": library_id})
    job = claim(uow)
    assert job.id == job_id
    with uow.write() as repos:
        if state is JobState.CANCELLED:
            repos.jobs.cancel(job_id)
        else:
            repos.jobs.end(job, state)
    return job_id


def drop_finished(uow: Uow, keep: int, spare: int = 0, limit: int = 100) -> int:
    with uow.write() as repos:
        return repos.jobs.drop_finished(keep, spare, limit)


def kept(uow: Uow) -> list[int]:
    return sorted(job.id for job in summaries(uow))


def test_the_newest_finished_jobs_of_each_library_and_kind_are_kept(uow: Uow) -> None:
    old = [ended(uow) for _ in range(2)]
    failed = ended(uow, JobState.FAILED)
    errors = ended(uow, JobState.DONE_WITH_ERRORS)
    cancelled = ended(uow, JobState.CANCELLED)
    other_library = ended(uow, library_id=2)
    other_kind = ended(uow, kind="other")
    no_library = [ended(uow, kind="cover", library_id=None) for _ in range(3)]

    dropped = drop_finished(uow, keep=2)

    assert dropped == 4
    assert kept(uow) == sorted([errors, cancelled, other_library, other_kind, *no_library[1:]])
    assert not {*old, failed, no_library[0]} & set(kept(uow))


def test_a_job_that_has_not_ended_is_never_dropped(uow: Uow) -> None:
    running = add(uow)
    claim(uow)
    queued = add(uow, payload={"library_id": 1})
    newer = [ended_after(uow) for _ in range(2)]

    drop_finished(uow, keep=0)

    assert kept(uow) == [running, queued]
    assert not set(newer) & set(kept(uow))


def ended_after(uow: Uow) -> int:
    """A job that ran in another lane, so that those queued before it are still queued."""
    job_id = add(uow, lane=Lane.LONG, payload={"library_id": 1})
    job = claim(uow, Lane.LONG)
    with uow.write() as repos:
        repos.jobs.end(job, JobState.DONE)
    return job_id


def test_the_newest_jobs_of_all_are_spared(uow: Uow) -> None:
    jobs = [ended(uow) for _ in range(4)]

    assert drop_finished(uow, keep=0, spare=3) == 1
    assert kept(uow) == jobs[1:]


def test_finished_jobs_are_dropped_a_few_at_a_time_with_their_failures(uow: Uow) -> None:
    jobs = []
    for _ in range(5):
        job_id = add(uow)
        job = claim(uow)
        with uow.write() as repos:
            repos.job_items.record(job, "a.cbz", "damaged")
            repos.jobs.end(job, JobState.DONE_WITH_ERRORS)
        jobs.append(job_id)

    assert drop_finished(uow, keep=1, limit=3) == 3
    assert kept(uow) == jobs[3:]
    assert drop_finished(uow, keep=1, limit=3) == 1
    assert drop_finished(uow, keep=1, limit=3) == 0
    with uow.read() as repos:
        assert [repos.job_items.of_job(job) != [] for job in jobs] == [False] * 4 + [True]
