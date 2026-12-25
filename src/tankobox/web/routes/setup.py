"""First-run setup: creating the admin account with the code from the log."""

import logging
from functools import partial

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool

from tankobox.application.auth import (
    PASSWORD_MAX_LENGTH,
    PASSWORD_MIN_LENGTH,
    SetupDoneError,
    WrongCodeError,
)
from tankobox.web.deps import Auth, HashingSlots, Limiter, errors, set_session_cookie
from tankobox.web.routes.auth import User, Username, count_attempt, report_failure

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api/setup", tags=["setup"])

_DONE = "Setup has already been done."
_WRONG_CODE = "That setup code is not right. The log shows the one from the latest start."


class SetupStatus(BaseModel):
    needed: bool


class SetupRequest(BaseModel):
    code: str = Field(max_length=64)
    username: Username
    password: str = Field(min_length=PASSWORD_MIN_LENGTH, max_length=PASSWORD_MAX_LENGTH)


@router.get("", response_model=SetupStatus)
def get_setup_status(auth: Auth) -> SetupStatus:
    return SetupStatus(needed=auth.needs_setup())


@router.post(
    "", status_code=201, response_model=User, responses=errors(403, 409, 413, 422, 429, 503)
)
async def create_admin(
    body: SetupRequest, request: Request, response: Response, auth: Auth, limiter: Limiter
) -> User:
    if not await run_in_threadpool(auth.needs_setup):
        raise HTTPException(409, _DONE)
    address, key = count_attempt(request, limiter)
    try:
        if not await run_in_threadpool(auth.check_setup_code, body.code):
            raise WrongCodeError
        limiter.refund(key)
        hashing: HashingSlots = request.app.state.hashing
        token = await hashing.run(
            partial(auth.create_admin, body.code, body.username, body.password)
        )
    except WrongCodeError:
        report_failure(limiter, address, key, "Wrong setup code")
        raise HTTPException(403, _WRONG_CODE) from None
    except SetupDoneError:
        raise HTTPException(409, _DONE) from None
    log.info("Setup done from %s", address)
    set_session_cookie(request, response, token)
    return User(username=body.username)
