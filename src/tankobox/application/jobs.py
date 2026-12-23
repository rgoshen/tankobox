"""The job queue: background work kept in the database, so it survives restarts.

The web process adds and reads jobs. The worker process claims and runs them.
"""

import logging
import threading
import time
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Any

from sqlalchemy import ColumnElement, and_, delete, func, or_, select, update
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker

from tankobox.infrastructure.db import is_locked, write_transaction
from tankobox.infrastructure.tables import Job as JobRow
from tankobox.infrastructure.tables import JobItem, Library, Setting

log = logging.getLogger(__name__)

# A job whose worker died this many times is failed rather than run again.
MAX_ATTEMPTS = 3
HEARTBEAT_KEY = "worker_heartbeat"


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


_NOT_STARTED = (JobState.QUEUED, JobState.WAITING)
UNFINISHED = (*_NOT_STARTED, JobState.RUNNING)
_RETRYABLE = (JobState.FAILED, JobState.DONE_WITH_ERRORS)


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


def job_summaries(
    session: Session, newest: int, also: Collection[int] | None = None
) -> list[JobSummary]:
    """The ``newest`` jobs, newest first. With ``also``, those and every unfinished one too."""
    latest = select(JobRow.id).order_by(JobRow.id.desc()).limit(newest)
    wanted: ColumnElement[bool] = JobRow.id.in_(latest)
    if also is not None:
        wanted = or_(wanted, JobRow.id.in_(also), JobRow.state.in_(UNFINISHED))
    return _summaries(session, wanted)


def latest_scans(session: Session) -> list[JobSummary]:
    """Each library's running scan, or else its newest, however many jobs have come since.

    A scan queued behind a running one, as the hourly schedule does, must not hide it.
    """
    library = JobRow.payload["library_id"].as_integer()
    place = func.row_number().over(
        partition_by=library,
        order_by=((JobRow.state == JobState.RUNNING).desc(), JobRow.id.desc()),
    )
    ranked = (
        select(JobRow.id, place.label("place"))
        .where(JobRow.kind == "scan", library.in_(select(Library.id)))
        .subquery()
    )
    return _summaries(session, JobRow.id.in_(select(ranked.c.id).where(ranked.c.place == 1)))


def _summaries(session: Session, wanted: ColumnElement[bool]) -> list[JobSummary]:
    rows = session.scalars(select(JobRow).where(wanted).order_by(JobRow.id.desc())).all()
    counts = dict(
        session.execute(
            select(JobItem.job_id, func.count())
            .where(JobItem.job_id.in_([row.id for row in rows]))
            .group_by(JobItem.job_id)
        ).all()
    )
    return [
        JobSummary(
            row.id,
            row.kind,
            JobState(row.state),
            row.done,
            row.total,
            row.message,
            row.payload.get("library_id"),
            row.created_at,
            counts.get(row.id, 0),
        )
        for row in rows
    ]


def job_failures(
    session: Session, job_ids: Collection[int], limit: int
) -> dict[int, list[tuple[str, str]]]:
    """Up to ``limit`` of the items each job could not do, each with its reason."""
    place = func.row_number().over(partition_by=JobItem.job_id, order_by=JobItem.id)
    ranked = (
        select(JobItem.job_id, JobItem.item, JobItem.reason, place.label("place"))
        .where(JobItem.job_id.in_(job_ids))
        .subquery()
    )
    query = select(ranked).where(ranked.c.place <= limit).order_by(ranked.c.job_id, ranked.c.place)
    failures: dict[int, list[tuple[str, str]]] = {}
    for row in session.execute(query):
        failures.setdefault(row.job_id, []).append((row.item, row.reason))
    return failures


class JobStopped(BaseException):
    """The job was cancelled, or the worker is stopping or no longer owns it.

    Not an ``Exception``, so a handler that catches the errors of single items lets it through.
    """


def _snapshot(row: JobRow) -> Job:
    return Job(
        id=row.id,
        kind=row.kind,
        payload=row.payload,
        lane=Lane(row.lane),
        state=JobState(row.state),
        worker_id=row.worker_id,
        attempts=row.attempts,
        done=row.done,
        total=row.total,
        message=row.message,
    )


def _claimed_by(job: Job) -> tuple[ColumnElement[bool], ...]:
    """Matches the job only while this claim of it is the latest."""
    return (JobRow.id == job.id, JobRow.worker_id == job.worker_id, JobRow.attempts == job.attempts)


def _running(job: Job) -> tuple[ColumnElement[bool], ...]:
    return (*_claimed_by(job), JobRow.state == JobState.RUNNING)


def _storable(text: str) -> str:
    """SQLite refuses the surrogates in a Linux filename that isn't UTF-8, so they are escaped."""
    return text.encode("utf-8", "backslashreplace").decode()


def cancel_library_jobs(session: Session, library_id: int) -> None:
    """Cancels the jobs for a library that is being removed, in the transaction removing it.

    SQLite gives the next library the same id, so no old job may run, or be retried, after.
    """
    session.execute(
        update(JobRow)
        .where(
            JobRow.payload["library_id"].as_integer() == library_id,
            JobRow.state.in_(
                (*_NOT_STARTED, JobState.RUNNING, JobState.FAILED, JobState.DONE_WITH_ERRORS)
            ),
        )
        .values(state=JobState.CANCELLED)
    )


def _utcnow() -> datetime:
    return datetime.now(UTC)


class JobQueue:
    def __init__(
        self, sessions: sessionmaker[Session], clock: Callable[[], datetime] = _utcnow
    ) -> None:
        self._sessions = sessions
        self._clock = clock

    def enqueue(
        self,
        kind: str,
        payload: dict[str, Any],
        lane: Lane,
        dedupe_key: str | None = None,
        *,
        session: Session | None = None,
        keep_newest: int | None = None,
    ) -> int:
        """Adds a job, or returns the oldest one with the same key that has not started yet.

        Two unstarted jobs can still share a key, when a running one is queued again after
        another was added. That is harmless, as handlers are safe to repeat.

        With ``session``, which must be a write transaction, the job is added as part of it.
        With ``keep_newest``, only that many jobs of this kind stay queued, and older ones are
        removed: for work that is asked for again if it is still wanted.
        """
        if session is None:
            with write_transaction(self._sessions) as own:
                return self.enqueue(
                    kind, payload, lane, dedupe_key, session=own, keep_newest=keep_newest
                )
        if dedupe_key is not None:
            waiting = session.scalar(
                select(JobRow.id)
                .where(JobRow.dedupe_key == dedupe_key, JobRow.state.in_(_NOT_STARTED))
                .order_by(JobRow.id)
                .limit(1)
            )
            if waiting is not None:
                return waiting
        row = JobRow(
            kind=kind,
            payload=payload,
            lane=lane,
            dedupe_key=dedupe_key,
            created_at=self._clock(),
        )
        session.add(row)
        session.flush()
        if keep_newest is not None:
            queued = (JobRow.kind == kind, JobRow.state == JobState.QUEUED)
            newest = select(JobRow.id).where(*queued).order_by(JobRow.id.desc()).limit(keep_newest)
            session.execute(delete(JobRow).where(*queued, JobRow.id.not_in(newest)))
        return row.id

    def get(self, job_id: int) -> Job | None:
        with self._sessions() as session:
            row = session.get(JobRow, job_id)
            return None if row is None else _snapshot(row)

    def failures(self, job_id: int) -> list[tuple[str, str]]:
        """The items a job could not do, each with its reason."""
        with self._sessions() as session:
            rows = session.execute(
                select(JobItem.item, JobItem.reason)
                .where(JobItem.job_id == job_id)
                .order_by(JobItem.id)
            )
            return [(item, reason) for item, reason in rows]

    def claim(self, lane: Lane, worker_id: str) -> Job | None:
        oldest = (
            select(JobRow.id)
            .where(JobRow.lane == lane, JobRow.state == JobState.QUEUED)
            .order_by(JobRow.id)
            .limit(1)
            .scalar_subquery()
        )
        with write_transaction(self._sessions) as session:
            row = session.scalar(
                update(JobRow)
                .where(JobRow.id == oldest)
                .values(
                    state=JobState.RUNNING,
                    worker_id=worker_id,
                    heartbeat_at=self._clock(),
                    attempts=JobRow.attempts + 1,
                )
                .returning(JobRow)
            )
            return None if row is None else _snapshot(row)

    def _set(self, *where: ColumnElement[bool], **values: Any) -> None:
        with write_transaction(self._sessions) as session:
            session.execute(update(JobRow).where(*where).values(**values))

    def is_running(self, job: Job, session: Session | None = None) -> bool:
        if session is None:
            with self._sessions() as own:
                return self.is_running(job, own)
        return session.scalar(select(JobRow.id).where(*_running(job))) is not None

    def heartbeat(self, job: Job) -> None:
        self._set(*_running(job), heartbeat_at=self._clock())

    def progress(self, job: Job, done: int, total: int, message: str) -> None:
        # A job cancelled while running still records how far it got.
        self._set(
            *_claimed_by(job),
            JobRow.state.in_((JobState.RUNNING, JobState.CANCELLED)),
            done=done,
            total=total,
            message=_storable(message),
        )

    def item_failed(self, job: Job, item: str, reason: str) -> None:
        """Records a failure. A repeated job reporting an item again replaces the reason."""
        item, reason = _storable(item), _storable(reason)
        with write_transaction(self._sessions) as session:
            if session.scalar(select(JobRow.id).where(*_claimed_by(job))) is None:
                return
            session.execute(delete(JobItem).where(JobItem.job_id == job.id, JobItem.item == item))
            session.add(JobItem(job_id=job.id, item=item, reason=reason))

    def finish(self, job: Job) -> None:
        with write_transaction(self._sessions) as session:
            failed = session.scalar(select(JobItem.id).where(JobItem.job_id == job.id).limit(1))
            state = JobState.DONE if failed is None else JobState.DONE_WITH_ERRORS
            session.execute(update(JobRow).where(*_running(job)).values(state=state))

    def fail(self, job: Job, message: str) -> None:
        self._set(*_running(job), state=JobState.FAILED, message=_storable(message))

    def release(self, job: Job) -> None:
        """Queues a running job again because the worker is stopping. Uses up no attempt."""
        self._set(
            *_running(job),
            state=JobState.QUEUED,
            worker_id=None,
            attempts=JobRow.attempts - 1,
            done=0,
            total=0,
            message="",
        )

    def cancel(self, job_id: int) -> bool:
        """Cancels an unfinished job. A running handler stops at its next check.

        False if there is no unfinished job with that id.
        """
        with write_transaction(self._sessions) as session:
            cancelled = session.scalar(
                update(JobRow)
                .where(JobRow.id == job_id, JobRow.state.in_(UNFINISHED))
                .values(state=JobState.CANCELLED)
                .returning(JobRow.id)
            )
        return cancelled is not None

    def retry_failed(self, job_id: int) -> bool:
        """Queues a job that finished with failures to run again from the start.

        False if there is no such job.
        """
        with write_transaction(self._sessions) as session:
            row = session.get(JobRow, job_id)
            if row is None or row.state not in _RETRYABLE:
                return False
            session.execute(delete(JobItem).where(JobItem.job_id == job_id))
            row.state = JobState.QUEUED
            row.worker_id = None
            row.attempts = row.done = row.total = 0
            row.message = ""
            return True

    def recover_stale(self, older_than: timedelta, own: Sequence[Job] = ()) -> int:
        """Takes back running jobs whose worker has stopped reporting, and counts them.

        A heartbeat that far in the future is stale too: the clock has been moved back.
        ``own`` are the claims the caller is still running, which are left alone.
        """
        with write_transaction(self._sessions) as session:
            now = self._clock()
            stale = session.scalars(
                select(JobRow).where(
                    JobRow.state == JobState.RUNNING,
                    or_(
                        JobRow.heartbeat_at < now - older_than,
                        JobRow.heartbeat_at > now + older_than,
                    ),
                    *[~and_(*_claimed_by(job)) for job in own],
                )
            ).all()
            for row in stale:
                log.warning("job %s (%s) stopped reporting", row.id, row.kind)
                row.worker_id = None
                if row.attempts >= MAX_ATTEMPTS:
                    row.state = JobState.FAILED
                    row.message = (
                        f"This job stopped unexpectedly {row.attempts} times,"
                        " so it was not tried again."
                    )
                else:
                    row.state = JobState.QUEUED
                    row.done = row.total = 0
                    row.message = ""
            return len(stale)

    def worker_heartbeat(self) -> None:
        with write_transaction(self._sessions) as session:
            session.merge(Setting(key=HEARTBEAT_KEY, value=self._clock().isoformat()))


def worker_is_alive(
    session: Session,
    max_age: timedelta = timedelta(seconds=60),
    now: datetime | None = None,
) -> bool:
    beat = session.scalar(select(Setting.value).where(Setting.key == HEARTBEAT_KEY))
    if beat is None:
        return False
    # Either way round, so that a clock moved back doesn't keep a dead worker alive.
    return abs((now or _utcnow()) - datetime.fromisoformat(beat)) <= max_age


def retry_while_locked(write: Callable[[], object], stopping: threading.Event, wait: float) -> bool:
    """Repeats ``write`` while another connection has the database locked.

    Returns False if ``stopping`` is set before it could be done.
    """
    while True:
        try:
            write()
            return True
        except OperationalError as error:
            if not is_locked(error):
                raise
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
        except OperationalError as error:
            if not is_locked(error):
                raise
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
        except Exception as error:
            if isinstance(error, OperationalError) and is_locked(error):
                raise
            log.exception("job %s: its last progress could not be saved", self._job.id)
            self._unwritten = None

    def item_failed(self, item: str, reason: str) -> None:
        self._patiently(lambda: self._queue.item_failed(self._job, item, reason))

    def raise_if_cancelled(self, session: Session | None = None) -> None:
        """Call between items. Raises ``JobStopped`` if the handler should not carry on.

        Before writing about something that can be removed, such as a library, pass the write
        transaction: the job then can't be cancelled between the check and the write.
        """
        if self._stopping.is_set():
            raise JobStopped
        if session is not None:
            running = self._queue.is_running(self._job, session)
        else:
            running = self._patiently(lambda: self._queue.is_running(self._job))
        if not running:
            raise JobStopped

    def _patiently[T](self, action: Callable[[], T]) -> T:
        result: list[T] = []
        if not retry_while_locked(
            lambda: result.append(action()), self._stopping, self._retry_wait
        ):
            raise JobStopped
        return result[0]
