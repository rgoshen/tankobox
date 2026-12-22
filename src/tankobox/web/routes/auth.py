"""Signing in and out. Also the steps that setup shares with login."""

import logging
import math
from functools import partial
from typing import Annotated

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field, StringConstraints

from tankobox.application.auth import PASSWORD_MAX_LENGTH, USERNAME_MAX_LENGTH
from tankobox.web.deps import (
    SESSION_COOKIE,
    Admin,
    Auth,
    Busy,
    HashingSlots,
    Limiter,
    Proxies,
    clear_session_cookie,
    errors,
    rate_key,
    set_session_cookie,
)

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["auth"])


# Setup and login must read a username alike, or a stray space locks the owner out.
Username = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=USERNAME_MAX_LENGTH)
]


class LoginRequest(BaseModel):
    username: Username
    password: str = Field(max_length=PASSWORD_MAX_LENGTH)


class User(BaseModel):
    username: str


def count_attempt(request: Request, limiter: Limiter) -> tuple[str, str]:
    """Counts an attempt at a password or setup code, or answers 429.

    Returns the client's address for the log, and the key to refund if the attempt succeeds.
    """
    proxies: Proxies = request.app.state.proxies
    address = proxies.client_address(request)
    key = rate_key(address)
    if (wait := limiter.acquire(key)) is not None:
        raise HTTPException(
            429,
            "Too many attempts. Try again later.",
            headers={"Retry-After": str(math.ceil(wait))},
        )
    return str(address), key


def report_failure(limiter: Limiter, address: str, key: str, what: str) -> None:
    log.warning("%s from %s", what, address)
    if limiter.newly_blocked(key):
        log.warning("%s is blocked for a while after too many failed attempts", address)


@router.post("/login", response_model=User, responses=errors(401, 403, 413, 422, 429, 503))
async def log_in(
    body: LoginRequest, request: Request, response: Response, auth: Auth, limiter: Limiter
) -> User:
    address, key = count_attempt(request, limiter)
    hashing: HashingSlots = request.app.state.hashing
    try:
        token = await hashing.run(partial(auth.log_in, body.username, body.password))
    except Busy:
        # Nothing was checked, so it is not an attempt.
        limiter.refund(key)
        raise
    if token is None:
        # The username is left out: people type passwords into that box by mistake.
        report_failure(limiter, address, key, "Login failed")
        raise HTTPException(401, "Wrong username or password.")
    limiter.refund(key)
    set_session_cookie(request, response, token)
    return User(username=body.username)


@router.post("/logout", status_code=204, responses=errors(401, 403))
def log_out(request: Request, response: Response, auth: Auth, admin: Admin) -> None:
    auth.log_out(request.cookies[SESSION_COOKIE])
    clear_session_cookie(request, response)


@router.get("/me", response_model=User, responses=errors(401))
def get_me(admin: Admin) -> User:
    return User(username=admin)
