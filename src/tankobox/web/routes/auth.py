"""Signing in and out. Also the steps that setup shares with login."""

import logging
import math
from collections.abc import Callable
from functools import partial

from anyio import to_thread
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

from tankobox.application.auth import PASSWORD_MAX_LENGTH, USERNAME_MAX_LENGTH
from tankobox.web.deps import (
    SESSION_COOKIE,
    Admin,
    Auth,
    Limiter,
    Proxies,
    clear_session_cookie,
    errors,
    rate_key,
    set_session_cookie,
)

log = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["auth"])


class LoginRequest(BaseModel):
    username: str = Field(max_length=USERNAME_MAX_LENGTH)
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


async def hashing[T](request: Request, work: Callable[[], T]) -> T:
    """Runs Argon2 work on another thread, only a few at a time: each takes much memory."""
    return await to_thread.run_sync(work, limiter=request.app.state.hashing)


@router.post("/login", response_model=User, responses=errors(401, 403, 422, 429))
async def log_in(
    body: LoginRequest, request: Request, response: Response, auth: Auth, limiter: Limiter
) -> User:
    address, key = count_attempt(request, limiter)
    token = await hashing(request, partial(auth.log_in, body.username, body.password))
    if token is None:
        # The username is left out: people type passwords into that box by mistake.
        log.warning("Login failed from %s", address)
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
