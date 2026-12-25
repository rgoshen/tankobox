"""The job queue's tables. Every method works in the caller's transaction."""

from collections.abc import Collection
from datetime import datetime
from typing import Any

from sqlalchemy import ColumnElement, and_, delete, func, or_, select, update
from sqlalchemy.orm import Session

from tankobox.application.ports.jobs import (
    FINISHED,
    NOT_STARTED,
    RETRYABLE,
    UNFINISHED,
    Job,
    JobState,
    JobSummary,
    Lane,
    NewJob,
    StaleJob,
)
from tankobox.infrastructure.tables import Job as JobRow
from tankobox.infrastructure.tables import JobItem, Library, Setting

HEARTBEAT_KEY = "worker_heartbeat"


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


class SqliteJobs:
    def __init__(self, session: Session) -> None:
        self._session = session

    def add(self, job: NewJob) -> int:
        row = JobRow(
            kind=job.kind,
            payload=job.payload,
            lane=job.lane,
            dedupe_key=job.dedupe_key,
            created_at=job.created_at,
        )
        self._session.add(row)
        self._session.flush()
        return row.id

    def find(self, job_id: int) -> Job | None:
        row = self._session.get(JobRow, job_id)
        return None if row is None else _snapshot(row)

    def waiting(self, dedupe_key: str) -> int | None:
        return self._session.scalar(
            select(JobRow.id)
            .where(JobRow.dedupe_key == dedupe_key, JobRow.state.in_(NOT_STARTED))
            .order_by(JobRow.id)
            .limit(1)
        )

    def drop_queued_beyond(self, kind: str, keep: int) -> None:
        queued = (JobRow.kind == kind, JobRow.state == JobState.QUEUED)
        newest = select(JobRow.id).where(*queued).order_by(JobRow.id.desc()).limit(keep)
        self._session.execute(delete(JobRow).where(*queued, JobRow.id.not_in(newest)))

    def drop_finished(self, keep: int, spare: int, limit: int) -> int:
        place = func.row_number().over(
            partition_by=(JobRow.payload["library_id"].as_integer(), JobRow.kind),
            order_by=JobRow.id.desc(),
        )
        ranked = (
            select(JobRow.id, place.label("place")).where(JobRow.state.in_(FINISHED)).subquery()
        )
        newest = select(JobRow.id).order_by(JobRow.id.desc()).limit(spare)
        doomed = (
            select(ranked.c.id)
            .where(ranked.c.place > keep, ranked.c.id.not_in(newest))
            .order_by(ranked.c.id)
            .limit(limit)
        )
        # Their failed items go with them, by the foreign key.
        gone = self._session.scalars(
            delete(JobRow).where(JobRow.id.in_(doomed)).returning(JobRow.id)
        )
        return len(gone.all())

    def newest(self, count: int, also: Collection[int] | None) -> list[JobSummary]:
        latest = select(JobRow.id).order_by(JobRow.id.desc()).limit(count)
        wanted: ColumnElement[bool] = JobRow.id.in_(latest)
        if also is not None:
            wanted = or_(wanted, JobRow.id.in_(also), JobRow.state.in_(UNFINISHED))
        return self._summaries(wanted)

    def latest_scans(self) -> list[JobSummary]:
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
        return self._summaries(JobRow.id.in_(select(ranked.c.id).where(ranked.c.place == 1)))

    def _summaries(self, wanted: ColumnElement[bool]) -> list[JobSummary]:
        rows = self._session.scalars(select(JobRow).where(wanted).order_by(JobRow.id.desc())).all()
        counts = dict(
            self._session.execute(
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

    def claim_next(self, lane: Lane, worker_id: str, now: datetime) -> Job | None:
        oldest = (
            select(JobRow.id)
            .where(JobRow.lane == lane, JobRow.state == JobState.QUEUED)
            .order_by(JobRow.id)
            .limit(1)
            .scalar_subquery()
        )
        row = self._session.scalar(
            update(JobRow)
            .where(JobRow.id == oldest)
            .values(
                state=JobState.RUNNING,
                worker_id=worker_id,
                heartbeat_at=now,
                attempts=JobRow.attempts + 1,
            )
            .returning(JobRow)
        )
        return None if row is None else _snapshot(row)

    def is_running(self, job: Job) -> bool:
        return self._session.scalar(select(JobRow.id).where(*_running(job))) is not None

    def _set(self, *where: ColumnElement[bool], **values: Any) -> None:
        self._session.execute(update(JobRow).where(*where).values(**values))

    def heartbeat(self, job: Job, now: datetime) -> None:
        self._set(*_running(job), heartbeat_at=now)

    def record_progress(self, job: Job, done: int, total: int, message: str) -> None:
        self._set(
            *_claimed_by(job),
            JobRow.state.in_((JobState.RUNNING, JobState.CANCELLED)),
            done=done,
            total=total,
            message=message,
        )

    def end(self, job: Job, state: JobState, message: str | None = None) -> None:
        values: dict[str, Any] = {"state": state}
        if message is not None:
            values["message"] = message
        self._set(*_running(job), **values)

    def release(self, job: Job) -> None:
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
        cancelled = self._session.scalar(
            update(JobRow)
            .where(JobRow.id == job_id, JobRow.state.in_(UNFINISHED))
            .values(state=JobState.CANCELLED)
            .returning(JobRow.id)
        )
        return cancelled is not None

    def cancel_for_library(self, library_id: int) -> None:
        self._set(
            JobRow.payload["library_id"].as_integer() == library_id,
            JobRow.state.in_((*UNFINISHED, *RETRYABLE)),
            state=JobState.CANCELLED,
        )

    def requeue_failed(self, job_id: int) -> bool:
        queued = self._session.scalar(
            update(JobRow)
            .where(JobRow.id == job_id, JobRow.state.in_(RETRYABLE))
            .values(state=JobState.QUEUED, worker_id=None, attempts=0, done=0, total=0, message="")
            .returning(JobRow.id)
        )
        return queued is not None

    def disown_stale(
        self, before: datetime, after: datetime, own: Collection[Job]
    ) -> list[StaleJob]:
        rows = self._session.execute(
            update(JobRow)
            .where(
                JobRow.state == JobState.RUNNING,
                or_(JobRow.heartbeat_at < before, JobRow.heartbeat_at > after),
                *[~and_(*_claimed_by(job)) for job in own],
            )
            .values(worker_id=None)
            .returning(JobRow.id, JobRow.kind, JobRow.attempts)
        )
        return sorted((StaleJob(*row) for row in rows), key=lambda job: job.id)

    def requeue_stale(self, job_id: int) -> None:
        self._set(JobRow.id == job_id, state=JobState.QUEUED, done=0, total=0, message="")

    def give_up_stale(self, job_id: int, message: str) -> None:
        self._set(JobRow.id == job_id, state=JobState.FAILED, message=message)


class SqliteJobItems:
    def __init__(self, session: Session) -> None:
        self._session = session

    def record(self, job: Job, item: str, reason: str) -> None:
        if self._session.scalar(select(JobRow.id).where(*_claimed_by(job))) is None:
            return
        self._session.execute(delete(JobItem).where(JobItem.job_id == job.id, JobItem.item == item))
        self._session.add(JobItem(job_id=job.id, item=item, reason=reason))
        self._session.flush()

    def any(self, job_id: int) -> bool:
        first = select(JobItem.id).where(JobItem.job_id == job_id).limit(1)
        return self._session.scalar(first) is not None

    def of_job(self, job_id: int) -> list[tuple[str, str]]:
        rows = self._session.execute(
            select(JobItem.item, JobItem.reason)
            .where(JobItem.job_id == job_id)
            .order_by(JobItem.id)
        )
        return [(item, reason) for item, reason in rows]

    def first_of(self, job_ids: Collection[int], limit: int) -> dict[int, list[tuple[str, str]]]:
        place = func.row_number().over(partition_by=JobItem.job_id, order_by=JobItem.id)
        ranked = (
            select(JobItem.job_id, JobItem.item, JobItem.reason, place.label("place"))
            .where(JobItem.job_id.in_(job_ids))
            .subquery()
        )
        query = (
            select(ranked).where(ranked.c.place <= limit).order_by(ranked.c.job_id, ranked.c.place)
        )
        items: dict[int, list[tuple[str, str]]] = {}
        for row in self._session.execute(query):
            items.setdefault(row.job_id, []).append((row.item, row.reason))
        return items

    def clear(self, job_id: int) -> None:
        self._session.execute(delete(JobItem).where(JobItem.job_id == job_id))


class SqliteWorker:
    def __init__(self, session: Session) -> None:
        self._session = session

    def beat(self, at: datetime) -> None:
        self._session.merge(Setting(key=HEARTBEAT_KEY, value=at.isoformat()))
        self._session.flush()

    def last_beat(self) -> datetime | None:
        beat = self._session.scalar(select(Setting.value).where(Setting.key == HEARTBEAT_KEY))
        return None if beat is None else datetime.fromisoformat(beat)
