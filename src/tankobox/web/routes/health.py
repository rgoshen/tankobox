"""Whether Tankobox is working, for Docker and monitoring. Public, so it says very little."""

import logging
from typing import Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel

from tankobox.application.jobs import worker_is_alive

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/health", tags=["health"])


class Health(BaseModel):
    status: Literal["ok", "unhealthy"]
    web: bool
    database: bool
    worker: bool


@router.get("", response_model=Health, responses={503: {"model": Health}})
def get_health(request: Request, response: Response) -> Health:
    database = worker = False
    try:
        with request.app.state.sessions() as session:
            worker = worker_is_alive(session)
        database = True
    except Exception:
        log.exception("the health check could not read the database")
    healthy = database and worker
    if not healthy:
        response.status_code = 503
    return Health(
        status="ok" if healthy else "unhealthy", web=True, database=database, worker=worker
    )
