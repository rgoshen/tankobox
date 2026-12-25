"""Background jobs, and the live updates about them and the libraries."""

from collections.abc import Collection
from dataclasses import asdict
from datetime import datetime
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Path, Query, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session, sessionmaker
from starlette.responses import JSONResponse, Response

from tankobox.application.auth import AuthService
from tankobox.application.jobs import (
    UNFINISHED,
    JobQueue,
    JobState,
    JobSummary,
    job_failures,
    job_summaries,
    latest_scans,
)
from tankobox.application.libraries import LibraryService
from tankobox.web.deps import SESSION_COOKIE, coded_errors, errors, require_admin
from tankobox.web.events import Entry, EventHub, EventStream, Reading
from tankobox.web.routes.libraries import Library

router = APIRouter(prefix="/api", tags=["jobs"], dependencies=[Depends(require_admin)])

# How many failed items a listed job carries. ``failure_count`` has the whole number.
_FAILURES_SHOWN = 50
# How many of the newest jobs a stream reports, beside the unfinished ones.
_JOBS_STREAMED = 20

JobId = Annotated[int, Path(ge=1, le=2**63 - 1)]


class Job(BaseModel):
    id: int
    kind: str
    state: JobState
    done: int
    total: int
    message: str
    library_id: int | None
    created_at: datetime
    failure_count: int


class Failure(BaseModel):
    item: str
    reason: str


class JobWithFailures(Job):
    failures: list[Failure]


def _job(summary: JobSummary) -> Job:
    return Job.model_validate(asdict(summary))


def read_events(
    sessions: sessionmaker[Session],
    libraries: LibraryService,
    auth: AuthService,
    watched: Collection[int],
) -> Reading:
    """One look at the database, for every stream."""
    with sessions() as session:
        jobs = job_summaries(session, _JOBS_STREAMED, watched)
    return Reading(
        {j.id: Entry(_job(j).model_dump_json(), j.state in UNFINISHED) for j in jobs},
        {
            library.id: Entry(Library.model_validate(library).model_dump_json())
            for library in libraries.libraries()
        },
        auth.live_sessions(),
    )


@router.get("/jobs", response_model=list[JobWithFailures], responses=errors(401, 422))
def list_jobs(
    request: Request, limit: Annotated[int, Query(ge=1, le=100)] = 50
) -> list[JobWithFailures]:
    """Newest first."""
    with request.app.state.sessions() as session:
        return _with_failures(session, job_summaries(session, limit))


@router.get("/jobs/latest-scans", response_model=list[JobWithFailures], responses=errors(401))
def list_latest_scans(request: Request) -> list[JobWithFailures]:
    """Each library's running scan, or else its newest one."""
    with request.app.state.sessions() as session:
        return _with_failures(session, latest_scans(session))


def _with_failures(session: Session, jobs: list[JobSummary]) -> list[JobWithFailures]:
    failures = job_failures(session, [job.id for job in jobs], _FAILURES_SHOWN)
    return [
        JobWithFailures(
            **asdict(job),
            failures=[Failure(item=i, reason=r) for i, r in failures.get(job.id, [])],
        )
        for job in jobs
    ]


def _refused(request: Request, job_id: int, code: str, detail: str) -> Response:
    queue: JobQueue = request.app.state.queue
    if queue.get(job_id) is None:
        return JSONResponse({"detail": "There is no such job.", "code": "job_not_found"}, 404)
    return JSONResponse({"detail": detail, "code": code}, 409)


@router.post(
    "/jobs/{job_id}/cancel",
    status_code=204,
    response_class=Response,
    responses=coded_errors(401, 403, 404, 409, 422),
)
def cancel_job(request: Request, job_id: JobId) -> Response:
    if request.app.state.queue.cancel(job_id):
        return Response(status_code=204)
    return _refused(request, job_id, "job_not_cancellable", "That job has already ended.")


@router.post(
    "/jobs/{job_id}/retry",
    status_code=204,
    response_class=Response,
    responses=coded_errors(401, 403, 404, 409, 422),
)
def retry_job(request: Request, job_id: JobId) -> Response:
    if request.app.state.queue.retry_failed(job_id):
        return Response(status_code=204)
    return _refused(
        request, job_id, "job_not_retryable", "Only a job with failures can be retried."
    )


_STREAM: dict[int | str, dict[str, Any]] = {
    200: {
        "description": "``job`` and ``library`` events: all at first, then what changes. One"
        " that has gone is sent as ``{id, removed: true}``.",
        "content": {"text/event-stream": {}},
    },
    **errors(401, 503),
}


@router.get("/events", response_class=Response, responses=_STREAM)
async def get_events(request: Request) -> Response:
    """Live updates. A browser that is refused one can poll ``/api/jobs`` instead."""
    hub: EventHub = request.app.state.events
    auth: AuthService = request.app.state.auth
    return EventStream(hub, auth.token_hash(request.cookies[SESSION_COOKIE]))
