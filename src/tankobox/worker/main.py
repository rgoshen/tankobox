"""Runs queued jobs, one thread per lane, until told to stop."""

import logging
import signal
import threading
import time
from collections.abc import Callable, Mapping
from datetime import timedelta
from functools import partial
from types import FrameType
from typing import Any
from uuid import uuid4

from tankobox.application.cover_job import make_missing_cover
from tankobox.application.folder_change import look_inside
from tankobox.application.jobs import (
    Job,
    JobContext,
    JobQueue,
    JobState,
    JobStopped,
    Lane,
    retry_while_locked,
)
from tankobox.application.scanning import queue_all_scans, scan_library
from tankobox.application.tidying import tidy_covers
from tankobox.config import Settings
from tankobox.infrastructure.archives import open_comic
from tankobox.infrastructure.comicinfo import parse_comicinfo
from tankobox.infrastructure.db import make_engine, session_factory
from tankobox.infrastructure.image_drawing import CoverFiles, PillowDrawing
from tankobox.infrastructure.jxl import Jxl
from tankobox.infrastructure.storage import storage_for
from tankobox.infrastructure.unit_of_work import SqliteUnitOfWork
from tankobox.logs import configure_logging

log = logging.getLogger(__name__)

# Must be safe to run again: a job interrupted by a restart starts over.
Handler = Callable[[JobContext, dict[str, Any]], None]

FAILED_MESSAGE = "Something went wrong. The log has the details."


class Worker:
    def __init__(
        self,
        queue: JobQueue,
        handlers: Mapping[str, Handler],
        *,
        poll: float = 0.5,
        heartbeat: float = 10.0,
        stale_after: timedelta = timedelta(seconds=60),
        cancel_grace: float = 30.0,
        schedule: Callable[[], object] | None = None,
        schedule_interval: float = 3600.0,
    ) -> None:
        self._queue = queue
        self._handlers = dict(handlers)
        self._poll = poll
        self._heartbeat = heartbeat
        self._stale_after = stale_after
        self._cancel_grace = cancel_grace
        # Queues the recurring jobs, at start and then every ``schedule_interval`` seconds.
        self._schedule = schedule
        self._schedule_interval = schedule_interval
        self._scheduled_at: float | None = None
        # When each running job was first seen cancelled, and which have been warned about.
        # Used by the heartbeat only.
        # Claims are keyed by job id and attempt.
        self._cancelled_at: dict[tuple[int, int], float] = {}
        self._warned: set[tuple[int, int]] = set()
        self._id = uuid4().hex
        self._stopping = threading.Event()
        self._stopped = threading.Event()
        # The jobs being run now, by id. Changed by lane threads, read by others.
        self._active: dict[int, Job] = {}
        self._lock = threading.Lock()
        self._lanes = [
            threading.Thread(target=self._run_lane, args=(lane,), name=f"lane-{lane}", daemon=True)
            for lane in Lane
        ]
        self._beats = threading.Thread(target=self._run_beats, name="heartbeat", daemon=True)

    def start(self) -> None:
        self._beat()
        for thread in (self._beats, *self._lanes):
            thread.start()

    def stop(self, timeout: float = 10.0) -> None:
        """Stops the lanes, queueing again any job that has not finished within ``timeout``."""
        self._stopping.set()
        deadline = time.monotonic() + timeout
        for lane in self._lanes:
            lane.join(max(0.0, deadline - time.monotonic()))
        for job in self._jobs():
            self._attempt(partial(self._queue.release, job))
        self._stopped.set()
        self._beats.join(timeout)

    def _jobs(self) -> list[Job]:
        with self._lock:
            return list(self._active.values())

    def _attempt(self, action: Callable[[], object]) -> None:
        """Does a piece of upkeep, which must not end the thread if it fails."""
        try:
            action()
        except Exception:
            log.exception("could not update the job queue")

    def _run_beats(self) -> None:
        while not self._stopped.wait(self._heartbeat):
            self._beat()

    def _beat(self) -> None:
        self._attempt(self._queue.worker_heartbeat)
        jobs = self._jobs()
        for job in jobs:
            self._attempt(partial(self._queue.heartbeat, job))
            self._attempt(partial(self._watch_cancelled, job))
        # Our own are left out: a pause of the machine can age them before a heartbeat lands.
        self._attempt(partial(self._queue.recover_stale, self._stale_after, own=jobs))
        self._attempt(self._run_schedule)

    def _run_schedule(self) -> None:
        now = time.monotonic()
        due = self._scheduled_at is None or now - self._scheduled_at >= self._schedule_interval
        if self._schedule is not None and due:
            # Noted only once it has worked, so that a failure is tried again at the next beat.
            self._schedule()
            self._scheduled_at = now

    def _watch_cancelled(self, job: Job) -> None:
        """Warns once if a cancelled job's handler carries on, as it holds up its lane."""
        claim = (job.id, job.attempts)
        current = self._queue.get(job.id)
        if claim in self._warned or current is None or current.state is not JobState.CANCELLED:
            return
        since = self._cancelled_at.setdefault(claim, time.monotonic())
        if time.monotonic() - since >= self._cancel_grace:
            self._warned.add(claim)
            log.warning(
                "job %s (%s) was cancelled but still running; its %s lane is waiting for it",
                job.id,
                job.kind,
                job.lane,
            )

    def _run_lane(self, lane: Lane) -> None:
        while not self._stopping.is_set():
            try:
                job = self._queue.claim(lane, self._id)
                if job is not None:
                    self._run_job(job)
                    continue
            except Exception:
                log.exception("the %s lane could not reach the job queue", lane)
            self._stopping.wait(self._poll)

    def _run_job(self, job: Job) -> None:
        with self._lock:
            self._active[job.id] = job
        try:
            self._handle(job)
        finally:
            with self._lock:
                del self._active[job.id]

    def _handle(self, job: Job) -> None:
        context = JobContext(self._queue, job, self._stopping, retry_wait=self._poll)
        end = partial(self._queue.finish, job)
        try:
            if self._stopping.is_set():
                raise JobStopped
            self._handlers[job.kind](context, job.payload)
        except JobStopped:
            # Changes nothing if the job was cancelled or taken over.
            end = partial(self._queue.release, job)
        except BaseException:
            log.exception("job %s (%s) failed", job.id, job.kind)
            end = partial(self._queue.fail, job, FAILED_MESSAGE)

        def write() -> None:
            context.flush_last()
            end()

        retry_while_locked(write, self._stopping, self._poll)


def run(handlers: Mapping[str, Handler] | None = None, settings: Settings | None = None) -> None:
    """The worker process: runs jobs until SIGTERM or Ctrl+C. The schema must be up to date.

    It also scans every library, at start and then every ``scan_interval_minutes``. ``handlers``
    replaces the ones for Tankobox's own jobs.
    """
    settings = settings or Settings()
    configure_logging()
    received: list[int] = []

    def note(signum: int, frame: FrameType | None) -> None:
        received.append(signum)

    previous = {number: signal.signal(number, note) for number in (signal.SIGTERM, signal.SIGINT)}
    engine = make_engine(settings.database_path)
    try:
        sessions = session_factory(engine)
        uow = SqliteUnitOfWork(sessions)
        queue = JobQueue(uow)
        if handlers is None:
            covers = CoverFiles(settings.config_dir)
            # Before the lanes start, as nothing is writing a cover yet.
            covers.tidy_at_start()
            drawing = PillowDrawing(Jxl())
            storages = partial(storage_for, libraries_dir=settings.libraries_dir)
            handlers = {
                "scan": partial(
                    scan_library,
                    uow=uow,
                    covers=covers,
                    drawing=drawing,
                    open_comic=open_comic,
                    parse_comicinfo=parse_comicinfo,
                    storages=storages,
                ),
                "tidy_covers": partial(tidy_covers, uow=uow, covers=covers),
                "cover": partial(
                    make_missing_cover,
                    uow=uow,
                    covers=covers,
                    drawing=drawing,
                    open_comic=open_comic,
                    storages=storages,
                ),
                "look_inside": partial(
                    look_inside,
                    uow=uow,
                    open_comic=open_comic,
                    storages=storages,
                ),
            }
        worker = Worker(
            queue,
            handlers,
            schedule=partial(queue_all_scans, uow, queue),
            schedule_interval=settings.scan_interval_minutes * 60,
        )
        worker.start()
        # Setting an event from a signal handler can deadlock, so this only looks at a list.
        while not received:
            time.sleep(0.2)
        worker.stop()
    finally:
        engine.dispose()
        for number, handler in previous.items():
            signal.signal(number, handler)
