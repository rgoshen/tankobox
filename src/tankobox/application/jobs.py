"""The job queue: background work kept in the database, so it survives restarts.

The web process adds and reads jobs. The worker process claims and runs them.
"""

import logging
import threading
import time
from collections.abc import Callable, Collection, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from tankobox.application.ports.jobs import UNFINISHED as UNFINISHED
from tankobox.application.ports.jobs import Job as Job
from tankobox.application.ports.jobs import JobRepositories, NewJob
from tankobox.application.ports.jobs import JobState as JobState
from tankobox.application.ports.jobs import JobSummary as JobSummary
from tankobox.application.ports.jobs import Lane as Lane
from tankobox.application.ports.unit_of_work import DatabaseBusy, UnitOfWork

log = logging.getLogger(__name__)

# A job whose worker died this many times is failed rather than run again.
MAX_ATTEMPTS = 3

# Of each library and kind, this many finished jobs are kept.
KEPT_PER_KIND = 5
# The live updates follow this many of the newest jobs, so those are kept whatever their kind.
NEWEST_STREAMED = 20
# Few enough that removing them holds the write lock only briefly.
_DROPPED_AT_ONCE = 100
# One tidy-up stops after this many batches, and the next goes on. Between two it waits, as a
# writer that finds the database locked only tries again at intervals, and could miss every
# opening between batches that follow each other at once.
_BATCHES_AT_ONCE = 10
_BETWEEN_BATCHES = 0.1

# A job with its failed items, each with its reason.
ListedJob = tuple[JobSummary, list[tuple[str, str]]]


class JobStopped(BaseException):
    """The job was cancelled, or the worker is stopping or no longer owns it.

    Not an ``Exception``, so a handler that catches the errors of single items lets it through.
    """


def _storable(text: str) -> str:
    """SQLite refuses the surrogates in a Linux filename that isn't UTF-8, so they are escaped."""
    return text.encode("utf-8", "backslashreplace").decode()


def cancel_library_jobs(repos: JobRepositories, library_id: int) -> None:
    """Cancels the jobs for a library that is being removed, in the transaction removing it.

    What they were to work on is gone with it, so none may run, or be retried, after.
    """
    repos.jobs.cancel_for_library(library_id)


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _with_failures(
    repos: JobRepositories, jobs: list[JobSummary], failures_shown: int
) -> list[ListedJob]:
    failures = repos.job_items.first_of([job.id for job in jobs], failures_shown)
    return [(job, failures.get(job.id, [])) for job in jobs]


class JobQueue:
    def __init__(
        self, uow: UnitOfWork[JobRepositories], clock: Callable[[], datetime] = _utcnow
    ) -> None:
        self._uow = uow
        self._clock = clock

    def enqueue(
        self,
        kind: str,
        payload: dict[str, Any],
        lane: Lane,
        dedupe_key: str | None = None,
        *,
        keep_newest: int | None = None,
    ) -> int:
        """Adds a job in a transaction of its own. See ``enqueue_in``."""
        with self._uow.write() as repos:
            return self.enqueue_in(repos, kind, payload, lane, dedupe_key, keep_newest=keep_newest)

    def enqueue_in(
        self,
        repos: JobRepositories,
        kind: str,
        payload: dict[str, Any],
        lane: Lane,
        dedupe_key: str | None = None,
        *,
        keep_newest: int | None = None,
    ) -> int:
        """Adds a job, or returns the oldest one with the same key that has not started yet.

        Two unstarted jobs can still share a key, when a running one is queued again after
        another was added. That is harmless, as handlers are safe to repeat.

        ``repos`` must be of a write transaction, which the job is added as part of.
        With ``keep_newest``, only that many jobs of this kind stay queued, and older ones are
        removed: for work that is asked for again if it is still wanted.
        """
        if dedupe_key is not None:
            waiting = repos.jobs.waiting(dedupe_key)
            if waiting is not None:
                return waiting
        job_id = repos.jobs.add(NewJob(kind, payload, lane, dedupe_key, self._clock()))
        if keep_newest is not None:
            repos.jobs.drop_queued_beyond(kind, keep_newest)
        return job_id

    def get(self, job_id: int) -> Job | None:
        with self._uow.read() as repos:
            return repos.jobs.find(job_id)

    def failures(self, job_id: int) -> list[tuple[str, str]]:
        """The items a job could not do, each with its reason."""
        with self._uow.read() as repos:
            return repos.job_items.of_job(job_id)

    def summaries(self, newest: int, also: Collection[int] | None = None) -> list[JobSummary]:
        """The ``newest`` jobs, newest first. With ``also``, those and every unfinished one too."""
        with self._uow.read() as repos:
            return repos.jobs.newest(newest, also)

    def recent(self, newest: int, failures_shown: int) -> list[ListedJob]:
        """The ``newest`` jobs, newest first, each with up to ``failures_shown`` of its failures."""
        with self._uow.read() as repos:
            return _with_failures(repos, repos.jobs.newest(newest, None), failures_shown)

    def latest_scans(self, failures_shown: int) -> list[ListedJob]:
        """Each library's running scan, or else its newest, however many jobs have come since.

        A scan queued behind a running one, as the hourly schedule does, must not hide it.
        """
        with self._uow.read() as repos:
            return _with_failures(repos, repos.jobs.latest_scans(), failures_shown)

    def claim(self, lane: Lane, worker_id: str) -> Job | None:
        with self._uow.write() as repos:
            return repos.jobs.claim_next(lane, worker_id, self._clock())

    def is_running(self, job: Job) -> bool:
        with self._uow.read() as repos:
            return self.is_running_in(repos, job)

    def is_running_in(self, repos: JobRepositories, job: Job) -> bool:
        return repos.jobs.is_running(job)

    def heartbeat(self, job: Job) -> None:
        with self._uow.write() as repos:
            repos.jobs.heartbeat(job, self._clock())

    def progress(self, job: Job, done: int, total: int, message: str) -> None:
        # A job cancelled while running still records how far it got.
        with self._uow.write() as repos:
            repos.jobs.record_progress(job, done, total, _storable(message))

    def item_failed(self, job: Job, item: str, reason: str) -> None:
        """Records a failure. A repeated job reporting an item again replaces the reason."""
        item, reason = _storable(item), _storable(reason)
        with self._uow.write() as repos:
            repos.job_items.record(job, item, reason)

    def finish(self, job: Job) -> None:
        with self._uow.write() as repos:
            state = JobState.DONE_WITH_ERRORS if repos.job_items.any(job.id) else JobState.DONE
            repos.jobs.end(job, state)

    def fail(self, job: Job, message: str) -> None:
        with self._uow.write() as repos:
            repos.jobs.end(job, JobState.FAILED, _storable(message))

    def release(self, job: Job) -> None:
        """Queues a running job again because the worker is stopping. Uses up no attempt."""
        with self._uow.write() as repos:
            repos.jobs.release(job)

    def prune(self, stopping: threading.Event | None = None) -> int:
        """Removes old finished jobs, a few in each transaction, and returns how many.

        It does not remove them all at once, and stops early once ``stopping`` is set.
        """
        stopping = stopping or threading.Event()
        total = 0
        for batch in range(_BATCHES_AT_ONCE):
            if stopping.wait(_BETWEEN_BATCHES if batch else 0):
                break
            with self._uow.write() as repos:
                dropped = repos.jobs.drop_finished(KEPT_PER_KIND, NEWEST_STREAMED, _DROPPED_AT_ONCE)
            total += dropped
            if dropped < _DROPPED_AT_ONCE:
                break
        return total

    def cancel(self, job_id: int) -> bool:
        """Cancels an unfinished job. A running handler stops at its next check.

        False if there is no unfinished job with that id.
        """
        with self._uow.write() as repos:
            return repos.jobs.cancel(job_id)

    def retry_failed(self, job_id: int) -> bool:
        """Queues a job that finished with failures to run again from the start.

        False if there is no such job.
        """
        with self._uow.write() as repos:
            if not repos.jobs.requeue_failed(job_id):
                return False
            repos.job_items.clear(job_id)
            return True

    def recover_stale(self, older_than: timedelta, own: Sequence[Job] = ()) -> int:
        """Takes back running jobs whose worker has stopped reporting, and counts them.

        A heartbeat that far in the future is stale too: the clock has been moved back.
        ``own`` are the claims the caller is still running, which are left alone.
        """
        with self._uow.write() as repos:
            now = self._clock()
            stale = repos.jobs.disown_stale(now - older_than, now + older_than, own)
            for job in stale:
                log.warning("job %s (%s) stopped reporting", job.id, job.kind)
                if job.attempts >= MAX_ATTEMPTS:
                    repos.jobs.give_up_stale(
                        job.id,
                        f"This job stopped unexpectedly {job.attempts} times,"
                        " so it was not tried again.",
                    )
                else:
                    repos.jobs.requeue_stale(job.id)
            return len(stale)

    def worker_heartbeat(self) -> None:
        with self._uow.write() as repos:
            repos.worker.beat(self._clock())

    def worker_is_alive(self, max_age: timedelta = timedelta(seconds=60)) -> bool:
        with self._uow.read() as repos:
            beat = repos.worker.last_beat()
        # Either way round, so that a clock moved back doesn't keep a dead worker alive.
        return beat is not None and abs(self._clock() - beat) <= max_age


def retry_while_locked(write: Callable[[], object], stopping: threading.Event, wait: float) -> bool:
    """Repeats ``write`` while another connection has the database locked.

    Returns False if ``stopping`` is set before it could be done.
    """
    while True:
        try:
            write()
            return True
        except DatabaseBusy:
            log.warning("the database is locked; trying again")
        if stopping.wait(wait):
            return False


class JobContext:
    """What a handler uses to report on its job. Call it from the handler's own thread only."""

    def __init__(
        self,
        queue: JobQueue,
        job: Job,
        stopping: threading.Event,
        *,
        monotonic: Callable[[], float] = time.monotonic,
        progress_interval: float = 0.5,
        retry_wait: float = 0.5,
    ) -> None:
        self._queue = queue
        self._job = job
        self._stopping = stopping
        self._monotonic = monotonic
        self._interval = progress_interval
        self._retry_wait = retry_wait
        self._unwritten: tuple[int, int, str] | None = None
        self._written_at: float | None = None

    def progress(self, done: int, total: int, message: str = "") -> None:
        """Records how far the job is. Writes at intervals, and always the last step."""
        self._unwritten = (done, total, message)
        now = self._monotonic()
        if (
            done != total
            and self._written_at is not None
            and now - self._written_at < self._interval
        ):
            return
        try:
            self.flush()
        except DatabaseBusy:
            return  # A later call, or the end of the job, writes it.
        self._written_at = now

    def flush(self) -> None:
        if self._unwritten is not None:
            self._queue.progress(self._job, *self._unwritten)
            self._unwritten = None

    def flush_last(self) -> None:
        """Writes what is left at the end of a job, giving it up if it can never be written.

        Raises only while the database is locked, so that a failed write can't stop the job ending.
        """
        try:
            self.flush()
        except DatabaseBusy:
            raise
        except Exception:
            log.exception("job %s: its last progress could not be saved", self._job.id)
            self._unwritten = None

    @property
    def stopping(self) -> bool:
        """Whether the worker is stopping. Cheap enough to ask between small steps."""
        return self._stopping.is_set()

    def prune_jobs(self) -> None:
        self._queue.prune(self._stopping)

    def item_failed(self, item: str, reason: str) -> None:
        self._patiently(lambda: self._queue.item_failed(self._job, item, reason))

    def raise_if_cancelled(self) -> None:
        """Call between items. Raises ``JobStopped`` if the handler should not carry on."""
        self._check_stopping()
        if not self._patiently(lambda: self._queue.is_running(self._job)):
            raise JobStopped

    def raise_if_cancelled_in(self, repos: JobRepositories) -> None:
        """``raise_if_cancelled`` inside the caller's write transaction.

        Use it before writing about something that can be removed, such as a library: the job
        then can't be cancelled between the check and the write.
        """
        self._check_stopping()
        if not self._queue.is_running_in(repos, self._job):
            raise JobStopped

    def _check_stopping(self) -> None:
        if self._stopping.is_set():
            raise JobStopped

    def _patiently[T](self, action: Callable[[], T]) -> T:
        result: list[T] = []
        if not retry_while_locked(
            lambda: result.append(action()), self._stopping, self._retry_wait
        ):
            raise JobStopped
        return result[0]
