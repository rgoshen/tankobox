"""Whether Tankobox is working, for Docker and monitoring. Public, so it says very little."""

import logging
import threading
from typing import Literal

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel

from tankobox.application.jobs import worker_is_alive

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/health", tags=["health"])
# Guards the record of whether the database could be read last time.
_state_lock = threading.Lock()


class Health(BaseModel):
    status: Literal["ok", "unhealthy"]
    web: bool
    database: bool
    worker: bool


def _log_change(request: Request, failure: Exception | None) -> None:
    """Logs when the database stops or starts being readable, not on every probe."""
    with _state_lock:
        was_ok = request.app.state.database_ok
        request.app.state.database_ok = failure is None
    if was_ok and failure is not None:
        log.error("the health check could not read the database", exc_info=failure)
    elif not was_ok and failure is None:
        log.info("the database can be read again")


@router.get("", response_model=Health, responses={503: {"model": Health}})
def get_health(request: Request, response: Response) -> Health:
    worker = False
    failure: Exception | None = None
    try:
        with request.app.state.sessions() as session:
            worker = worker_is_alive(session)
    except Exception as error:
        failure = error
    _log_change(request, failure)
    database = failure is None
    healthy = database and worker
    if not healthy:
        response.status_code = 503
    return Health(
        status="ok" if healthy else "unhealthy", web=True, database=database, worker=worker
    )


router.add_api_route("", get_health, methods=["HEAD"], include_in_schema=False)
