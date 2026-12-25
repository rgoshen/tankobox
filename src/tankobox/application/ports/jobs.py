"""What the job queue keeps: the jobs, what each could not do, and the worker's heartbeat."""

from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Any, Protocol


class JobState(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    WAITING = "waiting"
    DONE = "done"
    DONE_WITH_ERRORS = "done_with_errors"
    FAILED = "failed"
    CANCELLED = "cancelled"


class Lane(StrEnum):
    """Each lane runs one job at a time, so slow work only holds up its own lane."""

    INTERACTIVE = "interactive"
    SCAN = "scan"
    LONG = "long"


NOT_STARTED = (JobState.QUEUED, JobState.WAITING)
UNFINISHED = (*NOT_STARTED, JobState.RUNNING)
RETRYABLE = (JobState.FAILED, JobState.DONE_WITH_ERRORS)
FINISHED = (JobState.DONE, JobState.DONE_WITH_ERRORS, JobState.FAILED, JobState.CANCELLED)


@dataclass(frozen=True)
class Job:
    """A job as it was when read. ``worker_id`` and ``attempts`` identify one claim of it."""

    id: int
    kind: str
    payload: dict[str, Any]
    lane: Lane
    state: JobState
    worker_id: str | None
    attempts: int
    done: int
    total: int
    message: str


@dataclass(frozen=True)
class JobSummary:
    """A job as it may be shown: its payload, which can name server things, is left out."""

    id: int
    kind: str
    state: JobState
    done: int
    total: int
    message: str
    library_id: int | None
    created_at: datetime
    failure_count: int


@dataclass(frozen=True)
class NewJob:
    kind: str
    payload: dict[str, Any]
    lane: Lane
    dedupe_key: str | None
    created_at: datetime


@dataclass(frozen=True)
class StaleJob:
    """A running job that has just been taken from a worker that stopped reporting."""

    id: int
    kind: str
    attempts: int


class JobRepository(Protocol):
    """The jobs. A claim is current while its ``worker_id`` and ``attempts`` are the job's."""

    def add(self, job: NewJob) -> int:
        """Adds a queued job and returns its id."""

    def find(self, job_id: int) -> Job | None: ...

    def waiting(self, dedupe_key: str) -> int | None:
        """The oldest job with this key that has not started."""

    def drop_queued_beyond(self, kind: str, keep: int) -> None:
        """Removes all but the newest ``keep`` queued jobs of this kind."""

    def drop_finished(self, keep: int, spare: int, limit: int) -> int:
        """Removes up to ``limit`` finished jobs, oldest first, with their failed items, and
        returns how many. Of each library and kind, the newest ``keep`` finished ones stay, and
        so do the ``spare`` newest jobs of all.
        """

    def newest(self, count: int, also: Collection[int] | None) -> list[JobSummary]:
        """The ``count`` newest jobs, newest first. With ``also``, those and every
        unfinished one too."""

    def latest_scans(self) -> list[JobSummary]:
        """Each library's running scan, or else its newest, newest first."""

    def claim_next(self, lane: Lane, worker_id: str, now: datetime) -> Job | None:
        """Starts the oldest queued job of the lane for this worker. No other can claim it."""

    def is_running(self, job: Job) -> bool:
        """Whether this claim is current and the job has not been cancelled or ended."""

    def heartbeat(self, job: Job, now: datetime) -> None:
        """Does nothing unless ``is_running``."""

    def record_progress(self, job: Job, done: int, total: int, message: str) -> None:
        """Only for a current claim of a running or cancelled job."""

    def end(self, job: Job, state: JobState, message: str | None = None) -> None:
        """Does nothing unless ``is_running``. Without a message, the last one stays."""

    def release(self, job: Job) -> None:
        """Queues the job again, using up no attempt. Does nothing unless ``is_running``."""

    def cancel(self, job_id: int) -> bool:
        """False if there is no unfinished job with that id."""

    def cancel_for_library(self, library_id: int) -> None:
        """Cancels every job for the library that could still run or be retried."""

    def requeue_failed(self, job_id: int) -> bool:
        """Queues a job that ended with failures, as if new. False if there is no such job.

        Its failed items stay.
        """

    def disown_stale(
        self, before: datetime, after: datetime, own: Collection[Job]
    ) -> list[StaleJob]:
        """Takes from its worker every running job last heard from before ``before`` or
        after ``after``, except the ``own`` claims, and returns them in id order.

        In the same transaction, each is then given to ``requeue_stale`` or ``give_up_stale``.
        """

    def requeue_stale(self, job_id: int) -> None:
        """Queues a disowned job again. The attempt stays used."""

    def give_up_stale(self, job_id: int, message: str) -> None:
        """Fails a disowned job."""


class JobItemRepository(Protocol):
    """What jobs could not do, and why."""

    def record(self, job: Job, item: str, reason: str) -> None:
        """Replaces any earlier record of the item. Does nothing unless this claim is current,
        whatever the job's state.
        """

    def any(self, job_id: int) -> bool: ...

    def of_job(self, job_id: int) -> list[tuple[str, str]]:
        """Each item and reason, in the order reported."""

    def first_of(self, job_ids: Collection[int], limit: int) -> dict[int, list[tuple[str, str]]]:
        """Up to ``limit`` of each job's items. A job with none is left out."""

    def clear(self, job_id: int) -> None: ...


class WorkerRepository(Protocol):
    def beat(self, at: datetime) -> None: ...

    def last_beat(self) -> datetime | None: ...


class JobRepositories(Protocol):
    """What the job queue needs of one transaction."""

    @property
    def jobs(self) -> JobRepository: ...

    @property
    def job_items(self) -> JobItemRepository: ...

    @property
    def worker(self) -> WorkerRepository: ...
