"""The application's ports kept in memory, for fast tests of its rules.

mypy checks this file along with ``src``, so it can't drift from the ports unnoticed.
"""

import json
from collections.abc import Collection, Iterator
from contextlib import contextmanager
from copy import deepcopy
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any

from tankobox.application.ports.folders import LibraryLocation, WriteAccess
from tankobox.application.ports.jobs import (
    FINISHED,
    NOT_STARTED,
    RETRYABLE,
    UNFINISHED,
    Job,
    JobRepositories,
    JobState,
    JobSummary,
    Lane,
    NewJob,
    StaleJob,
)
from tankobox.application.ports.libraries import (
    LibraryInfo,
    LibraryRepositories,
    LocalLibrary,
    NewLibrary,
)
from tankobox.application.ports.login import LoginRepositories, SessionRecord
from tankobox.application.ports.unit_of_work import DatabaseBusy, UnitOfWork
from tankobox.domain.comic import FileStatus, LibraryStatus, LibraryType


@dataclass(frozen=True)
class _Job:
    """A job and what is kept about it besides."""

    job: Job
    dedupe_key: str | None
    created_at: datetime
    heard_at: datetime | None = None


@dataclass
class _Library:
    """A library, and what a scan keeps about it. Tests set the latter, as scans are not here."""

    new: NewLibrary
    status: LibraryStatus = LibraryStatus.ONLINE
    comics: list[FileStatus] = field(default_factory=list)
    pending_missing: int = 0
    waiting_ids: list[int] = field(default_factory=list)
    approved_ids: list[int] = field(default_factory=list)


@dataclass
class _Data:
    # Each admin's password hash, by username.
    admins: dict[str, str] = field(default_factory=dict)
    sessions: dict[str, SessionRecord] = field(default_factory=dict)
    code_hash: str | None = None
    # By id, in the order added.
    jobs: dict[int, _Job] = field(default_factory=dict)
    last_job_id: int = 0
    # Each job's failed items and their reasons, in the order reported.
    job_items: dict[int, dict[str, str]] = field(default_factory=dict)
    last_beat: datetime | None = None
    # By id, in the order added.
    libraries: dict[int, _Library] = field(default_factory=dict)
    last_library_id: int = 0


class _Transaction:
    """What one block sees: what has been committed, until it writes something of its own."""

    def __init__(self, uow: MemoryUnitOfWork) -> None:
        self._uow = uow
        self.own: _Data | None = None
        self.ended = False

    def _check(self) -> None:
        if self.ended:
            raise RuntimeError("this transaction has ended")

    def look(self) -> _Data:
        self._check()
        return self._uow.committed if self.own is None else self.own

    def change(self) -> _Data:
        self._check()
        if self.own is None:
            self._uow.lock(self)
            self.own = deepcopy(self._uow.committed)
        return self.own


class _Admins:
    def __init__(self, transaction: _Transaction) -> None:
        self._transaction = transaction

    def exists(self) -> bool:
        return bool(self._transaction.look().admins)

    def username(self) -> str | None:
        return next(iter(self._transaction.look().admins), None)

    def password_hash(self, username: str) -> str | None:
        return self._transaction.look().admins.get(username)

    def has_password_hash(self, password_hash: str) -> bool:
        return password_hash in self._transaction.look().admins.values()

    def add(self, username: str, password_hash: str) -> None:
        admins = self._transaction.change().admins
        if username in admins:
            raise ValueError("there is already an admin of that name")
        admins[username] = password_hash

    def set_password_hash(self, password_hash: str) -> bool:
        username = self.username()
        if username is None:
            return False
        self._transaction.change().admins[username] = password_hash
        return True


class _LoginSessions:
    def __init__(self, transaction: _Transaction) -> None:
        self._transaction = transaction

    def find(self, token_hash: str) -> SessionRecord | None:
        return self._transaction.look().sessions.get(token_hash)

    def add(self, session: SessionRecord) -> None:
        if session.expires_at.utcoffset() is None:
            raise ValueError("a time zone is required")
        sessions = self._transaction.change().sessions
        if session.token_hash in sessions:
            raise ValueError("there is already a session with that token")
        sessions[session.token_hash] = session

    def renew(self, token_hash: str, expires_at: datetime, now: datetime) -> bool:
        if expires_at.utcoffset() is None:
            raise ValueError("a time zone is required")
        session = self.find(token_hash)
        if session is None or session.expires_at <= now:
            return False
        self._transaction.change().sessions[token_hash] = SessionRecord(token_hash, expires_at)
        return True

    def live(self, now: datetime) -> frozenset[str]:
        sessions = self._transaction.look().sessions
        return frozenset(token for token, session in sessions.items() if session.expires_at > now)

    def delete(self, token_hash: str) -> None:
        self._transaction.change().sessions.pop(token_hash, None)

    def delete_expired(self, now: datetime) -> None:
        sessions = self._transaction.change().sessions
        for token in sessions.keys() - self.live(now):
            del sessions[token]

    def delete_all(self) -> None:
        self._transaction.change().sessions.clear()


class _SetupCode:
    def __init__(self, transaction: _Transaction) -> None:
        self._transaction = transaction

    def stored_hash(self) -> str | None:
        return self._transaction.look().code_hash

    def store(self, code_hash: str) -> None:
        self._transaction.change().code_hash = code_hash

    def clear(self) -> None:
        self._transaction.change().code_hash = None


def _is_claim(job: Job, claim: Job) -> bool:
    return (job.id, job.worker_id, job.attempts) == (claim.id, claim.worker_id, claim.attempts)


class _Jobs:
    def __init__(self, transaction: _Transaction) -> None:
        self._transaction = transaction

    def add(self, job: NewJob) -> int:
        data = self._transaction.change()
        data.last_job_id += 1
        job_id = data.last_job_id
        # Kept as JSON, as the database keeps it.
        payload = json.loads(json.dumps(job.payload))
        added = Job(job_id, job.kind, payload, job.lane, JobState.QUEUED, None, 0, 0, 0, "")
        data.jobs[job_id] = _Job(added, job.dedupe_key, job.created_at)
        return job_id

    def find(self, job_id: int) -> Job | None:
        row = self._transaction.look().jobs.get(job_id)
        return None if row is None else deepcopy(row.job)

    def waiting(self, dedupe_key: str) -> int | None:
        return next(
            (
                job_id
                for job_id, row in self._transaction.look().jobs.items()
                if row.dedupe_key == dedupe_key and row.job.state in NOT_STARTED
            ),
            None,
        )

    def drop_queued_beyond(self, kind: str, keep: int) -> None:
        data = self._transaction.change()
        queued = [
            job_id
            for job_id, row in data.jobs.items()
            if row.job.kind == kind and row.job.state is JobState.QUEUED
        ]
        for job_id in queued[: max(0, len(queued) - keep)]:
            del data.jobs[job_id]
            data.job_items.pop(job_id, None)

    def drop_finished(self, keep: int, spare: int, limit: int) -> int:
        data = self._transaction.change()
        newest = set(sorted(data.jobs, reverse=True)[:spare])
        seen: dict[tuple[int | None, str], int] = {}
        doomed: list[int] = []
        for job_id, row in sorted(data.jobs.items(), reverse=True):
            if row.job.state not in FINISHED:
                continue
            group = (row.job.payload.get("library_id"), row.job.kind)
            seen[group] = seen.get(group, 0) + 1
            if seen[group] > keep and job_id not in newest:
                doomed.append(job_id)
        for job_id in sorted(doomed)[:limit]:
            del data.jobs[job_id]
            data.job_items.pop(job_id, None)
        return len(sorted(doomed)[:limit])

    def newest(self, count: int, also: Collection[int] | None) -> list[JobSummary]:
        jobs = self._transaction.look().jobs
        wanted = set(sorted(jobs, reverse=True)[:count])
        if also is not None:
            wanted |= {i for i, row in jobs.items() if i in also or row.job.state in UNFINISHED}
        return self._summaries(wanted)

    def latest_scans(self) -> list[JobSummary]:
        data = self._transaction.look()
        best: dict[int, tuple[bool, int]] = {}
        for job_id, row in data.jobs.items():
            library_id = row.job.payload.get("library_id")
            if row.job.kind == "scan" and library_id in data.libraries:
                place = (row.job.state is JobState.RUNNING, job_id)
                best[library_id] = max(best.get(library_id, place), place)
        return self._summaries({job_id for _, job_id in best.values()})

    def _summaries(self, wanted: set[int]) -> list[JobSummary]:
        data = self._transaction.look()
        return [
            JobSummary(
                job_id,
                row.job.kind,
                row.job.state,
                row.job.done,
                row.job.total,
                row.job.message,
                row.job.payload.get("library_id"),
                row.created_at,
                len(data.job_items.get(job_id, {})),
            )
            for job_id, row in sorted(data.jobs.items(), reverse=True)
            if job_id in wanted
        ]

    def claim_next(self, lane: Lane, worker_id: str, now: datetime) -> Job | None:
        for job_id, row in self._transaction.change().jobs.items():
            if row.job.lane is lane and row.job.state is JobState.QUEUED:
                self._set(
                    job_id,
                    state=JobState.RUNNING,
                    worker_id=worker_id,
                    attempts=row.job.attempts + 1,
                )
                self._heard(job_id, now)
                return self.find(job_id)
        return None

    def _set(self, job_id: int, **values: Any) -> None:
        jobs = self._transaction.change().jobs
        jobs[job_id] = replace(jobs[job_id], job=replace(jobs[job_id].job, **values))

    def _heard(self, job_id: int, now: datetime) -> None:
        jobs = self._transaction.change().jobs
        jobs[job_id] = replace(jobs[job_id], heard_at=now)

    def _claimed(self, claim: Job) -> Job | None:
        row = self._transaction.look().jobs.get(claim.id)
        return row.job if row is not None and _is_claim(row.job, claim) else None

    def is_running(self, job: Job) -> bool:
        current = self._claimed(job)
        return current is not None and current.state is JobState.RUNNING

    def heartbeat(self, job: Job, now: datetime) -> None:
        if self.is_running(job):
            self._heard(job.id, now)

    def record_progress(self, job: Job, done: int, total: int, message: str) -> None:
        current = self._claimed(job)
        if current is not None and current.state in (JobState.RUNNING, JobState.CANCELLED):
            self._set(job.id, done=done, total=total, message=message)

    def end(self, job: Job, state: JobState, message: str | None = None) -> None:
        if self.is_running(job):
            self._set(job.id, state=state)
            if message is not None:
                self._set(job.id, message=message)

    def release(self, job: Job) -> None:
        if self.is_running(job):
            self._set(
                job.id,
                state=JobState.QUEUED,
                worker_id=None,
                attempts=job.attempts - 1,
                done=0,
                total=0,
                message="",
            )

    def cancel(self, job_id: int) -> bool:
        current = self.find(job_id)
        if current is None or current.state not in UNFINISHED:
            return False
        self._set(job_id, state=JobState.CANCELLED)
        return True

    def cancel_for_library(self, library_id: int) -> None:
        for job_id, row in list(self._transaction.change().jobs.items()):
            if row.job.payload.get("library_id") == library_id and row.job.state in (
                *UNFINISHED,
                *RETRYABLE,
            ):
                self._set(job_id, state=JobState.CANCELLED)

    def requeue_failed(self, job_id: int) -> bool:
        current = self.find(job_id)
        if current is None or current.state not in RETRYABLE:
            return False
        self._set(
            job_id,
            state=JobState.QUEUED,
            worker_id=None,
            attempts=0,
            done=0,
            total=0,
            message="",
        )
        return True

    def disown_stale(
        self, before: datetime, after: datetime, own: Collection[Job]
    ) -> list[StaleJob]:
        stale: list[StaleJob] = []
        for job_id, row in list(self._transaction.change().jobs.items()):
            job, heard = row.job, row.heard_at
            if job.state is not JobState.RUNNING or heard is None or before <= heard <= after:
                continue
            if not any(_is_claim(job, claim) for claim in own):
                self._set(job_id, worker_id=None)
                stale.append(StaleJob(job_id, job.kind, job.attempts))
        return stale

    def requeue_stale(self, job_id: int) -> None:
        if self.find(job_id) is not None:
            self._set(job_id, state=JobState.QUEUED, done=0, total=0, message="")

    def give_up_stale(self, job_id: int, message: str) -> None:
        if self.find(job_id) is not None:
            self._set(job_id, state=JobState.FAILED, message=message)


class _JobItems:
    def __init__(self, transaction: _Transaction) -> None:
        self._transaction = transaction

    def record(self, job: Job, item: str, reason: str) -> None:
        data = self._transaction.change()
        row = data.jobs.get(job.id)
        if row is None or not _is_claim(row.job, job):
            return
        items = data.job_items.setdefault(job.id, {})
        items.pop(item, None)
        items[item] = reason

    def any(self, job_id: int) -> bool:
        return bool(self._transaction.look().job_items.get(job_id))

    def of_job(self, job_id: int) -> list[tuple[str, str]]:
        return list(self._transaction.look().job_items.get(job_id, {}).items())

    def first_of(self, job_ids: Collection[int], limit: int) -> dict[int, list[tuple[str, str]]]:
        found = {job_id: self.of_job(job_id)[:limit] for job_id in job_ids}
        return {job_id: items for job_id, items in found.items() if items}

    def clear(self, job_id: int) -> None:
        self._transaction.change().job_items.pop(job_id, None)


class _Worker:
    def __init__(self, transaction: _Transaction) -> None:
        self._transaction = transaction

    def beat(self, at: datetime) -> None:
        self._transaction.change().last_beat = at

    def last_beat(self) -> datetime | None:
        return self._transaction.look().last_beat


class _Libraries:
    def __init__(self, transaction: _Transaction) -> None:
        self._transaction = transaction

    def all(self) -> list[LibraryInfo]:
        return [self._info(library_id) for library_id in self._transaction.look().libraries]

    def find(self, library_id: int) -> LibraryInfo | None:
        known = library_id in self._transaction.look().libraries
        return self._info(library_id) if known else None

    def _info(self, library_id: int) -> LibraryInfo:
        library = self._transaction.look().libraries[library_id]
        new = library.new
        return LibraryInfo(
            library_id,
            new.name,
            new.type,
            new.root_path,
            library.status,
            new.writable,
            new.writable_reason,
            sum(status is not FileStatus.MISSING for status in library.comics),
            library.pending_missing,
        )

    def location(self, library_id: int) -> LibraryLocation | None:
        library = self._transaction.look().libraries.get(library_id)
        return None if library is None else LibraryLocation("local", library.new.root_path)

    def local(self) -> list[LocalLibrary]:
        libraries = self._transaction.look().libraries.values()
        return [LocalLibrary(library.new.name, library.new.root_path) for library in libraries]

    def add(self, library: NewLibrary) -> int:
        data = self._transaction.change()
        data.last_library_id += 1
        data.libraries[data.last_library_id] = _Library(library)
        return data.last_library_id

    def _changing(self, library_id: int) -> _Library | None:
        return self._transaction.change().libraries.get(library_id)

    def change(self, library_id: int, name: str | None, type: LibraryType | None) -> bool:
        library = self._changing(library_id)
        if library is None:
            return False
        new = library.new
        library.new = replace(new, name=name or new.name, type=type or new.type)
        return True

    def record_access(self, library_id: int, access: WriteAccess | None) -> bool:
        library = self._changing(library_id)
        if library is None:
            return False
        if access is not None:
            library.new = replace(
                library.new, writable=access.writable, writable_reason=access.reason
            )
        return True

    def approve_waiting(self, library_id: int) -> bool:
        library = self._changing(library_id)
        if library is None or not library.pending_missing:
            return False
        library.approved_ids = list(library.waiting_ids)
        return True

    def remove(self, library_id: int) -> bool:
        return self._transaction.change().libraries.pop(library_id, None) is not None


class _Repositories:
    def __init__(self, transaction: _Transaction) -> None:
        self.admins = _Admins(transaction)
        self.login_sessions = _LoginSessions(transaction)
        self.setup_code = _SetupCode(transaction)
        self.jobs = _Jobs(transaction)
        self.job_items = _JobItems(transaction)
        self.worker = _Worker(transaction)
        self.libraries = _Libraries(transaction)


class MemoryUnitOfWork:
    """Locks, commits and discards as SQLite does, except that a busy database never waits."""

    def __init__(self) -> None:
        self.committed = _Data()
        self._open: list[_Transaction] = []
        self._writer: _Transaction | None = None

    @property
    def active(self) -> bool:
        """Whether a transaction is running."""
        return bool(self._open)

    @property
    def writing(self) -> bool:
        """Whether one of them holds the write lock."""
        return self._writer is not None

    def lock(self, transaction: _Transaction) -> None:
        if self._writer is not None:
            raise DatabaseBusy
        self._writer = transaction

    @contextmanager
    def _transaction(self) -> Iterator[_Transaction]:
        transaction = _Transaction(self)
        self._open.append(transaction)
        try:
            yield transaction
        finally:
            transaction.ended = True
            self._open.remove(transaction)
            if self._writer is transaction:
                self._writer = None

    @contextmanager
    def read(self) -> Iterator[_Repositories]:
        with self._transaction() as transaction:
            yield _Repositories(transaction)

    @contextmanager
    def write(self) -> Iterator[_Repositories]:
        with self._transaction() as transaction:
            data = transaction.change()
            yield _Repositories(transaction)
            self.committed = data


def _checked_against_the_login_port(uow: MemoryUnitOfWork) -> UnitOfWork[LoginRepositories]:
    return uow


def _checked_against_the_job_port(uow: MemoryUnitOfWork) -> UnitOfWork[JobRepositories]:
    return uow


def _checked_against_the_library_port(uow: MemoryUnitOfWork) -> UnitOfWork[LibraryRepositories]:
    return uow
