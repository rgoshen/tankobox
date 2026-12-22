"""Builds the FastAPI application, and runs it with uvicorn.

Everything under /api needs a session unless it is listed in ``PUBLIC``. That is enforced
around the whole application rather than route by route, so a route or mounted application
added later is protected without saying so.
"""

import logging
from collections.abc import AsyncIterator, Iterable
from contextlib import asynccontextmanager
from importlib.metadata import version

import uvicorn
from anyio import CapacityLimiter
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import MutableHeaders
from starlette.requests import HTTPConnection
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from tankobox.application.auth import AuthService, RateLimiter
from tankobox.config import Settings
from tankobox.infrastructure.db import make_engine, session_factory
from tankobox.logs import configure_logging
from tankobox.web.deps import SESSION_COOKIE, Proxies, set_session_cookie
from tankobox.web.routes import auth, health, setup

log = logging.getLogger(__name__)

PUBLIC = frozenset(
    {
        ("GET", "/api/setup"),
        ("POST", "/api/setup"),
        ("POST", "/api/login"),
        ("GET", "/api/health"),
    }
)
# Methods that change nothing. Every other one must prove it came from our own pages.
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})

_MAX_BODY_BYTES = 64 * 1024
# How many Argon2 hashes may run at once, each using 64 MiB.
_HASHES_AT_ONCE = 2

# The built web app loads nothing from anywhere else. Vite inlines small assets as data: URLs.
_SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data: blob:; font-src 'self' data:; "
        "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
}

_FAILED_MESSAGE = "Something went wrong. The log has the details."


def _api_path(scope: Scope) -> str | None:
    """The path as the router sees it, if it is under /api."""
    path: str = scope["path"].removeprefix(scope.get("root_path", ""))
    return path if path == "/api" or path.startswith("/api/") else None


def _refusal(status: int, detail: str) -> JSONResponse:
    return JSONResponse({"detail": detail}, status)


class _Guard:
    """Refuses cross-site changes, and requests under /api that have no session."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan" or (path := _api_path(scope)) is None:
            await self._app(scope, receive, send)
            return
        if scope["type"] != "http":
            # There are no websockets, so any that appears is refused until it is protected.
            await send({"type": "websocket.close", "code": 1008})
            return

        connection = HTTPConnection(scope)
        method: str = scope["method"]
        if method not in _SAFE_METHODS:
            proxies: Proxies = scope["app"].state.proxies
            if connection.headers.get("x-tankobox") != "1" or not proxies.origin_allowed(
                connection
            ):
                await _refusal(403, "This request did not come from Tankobox.")(
                    scope, receive, send
                )
                return
        if (method, path) in PUBLIC:
            await self._app(scope, receive, send)
            return

        token = connection.cookies.get(SESSION_COOKIE)
        service: AuthService = scope["app"].state.auth
        signed_in = await run_in_threadpool(service.authenticate, token) if token else None
        if token is None or signed_in is None:
            await _refusal(401, "Sign in first.")(scope, receive, send)
            return
        scope.setdefault("state", {})["admin"] = signed_in.username
        if signed_in.renewed:
            send = _renewing(connection, token, send)
        await self._app(scope, receive, send)


def _renewing(connection: HTTPConnection, token: str, send: Send) -> Send:
    """Sends the cookie again with the response, so the browser keeps it as long as we do."""

    async def wrapped(message: Message) -> None:
        if message["type"] == "http.response.start":
            headers = MutableHeaders(scope=message)
            # A route that set the cookie itself, as logout does, knows better.
            if not _sets_session_cookie(headers.getlist("set-cookie")):
                response = Response()
                set_session_cookie(connection, response, token)
                headers.append("set-cookie", response.headers["set-cookie"])
        await send(message)

    return wrapped


def _sets_session_cookie(cookies: Iterable[str]) -> bool:
    return any(cookie.startswith(f"{SESSION_COOKIE}=") for cookie in cookies)


class _Shell:
    """The outermost layer: security headers on every response, and no error details."""

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        started = False
        is_api = _api_path(scope) is not None

        async def send_with_headers(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                headers = MutableHeaders(scope=message)
                for name, value in _SECURITY_HEADERS.items():
                    headers.setdefault(name, value)
                if is_api:
                    headers.setdefault("Cache-Control", "no-store")
            await send(message)

        try:
            await self._app(scope, receive, send_with_headers)
        except Exception:
            log.exception("a request failed")
            if started:
                raise
            await _refusal(500, _FAILED_MESSAGE)(scope, receive, send_with_headers)


async def _invalid_request(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, RequestValidationError)
    # Only where and why: the value that was refused may be a password.
    detail = "; ".join(
        f"{'.'.join(str(part) for part in problem['loc'])}: {problem['msg']}"
        for problem in error.errors()
    )
    return _refusal(422, detail)


def _operation_id(route: APIRoute) -> str:
    # Task 14 generates TypeScript from these, so they are the function names.
    return route.name


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    service: AuthService = app.state.auth
    service.purge_expired()
    if code := service.issue_setup_code():
        # The one secret that is logged: it is how the owner proves the server is theirs.
        log.info("No admin account yet. Setup code: %s", code)
    try:
        yield
    finally:
        app.state.engine.dispose()


def create_app(settings: Settings) -> FastAPI:
    """The web application. The database schema must be up to date before it starts."""
    app = FastAPI(
        title="Tankobox",
        version=version("tankobox"),
        lifespan=_lifespan,
        # Not served. ``app.openapi()`` still describes the API.
        openapi_url=None,
        docs_url=None,
        redoc_url=None,
        generate_unique_id_function=_operation_id,
        max_body_size=_MAX_BODY_BYTES,
    )
    app.state.engine = make_engine(settings.database_path)
    app.state.sessions = session_factory(app.state.engine)
    app.state.auth = AuthService(app.state.sessions)
    app.state.limiter = RateLimiter()
    app.state.hashing = CapacityLimiter(_HASHES_AT_ONCE)
    app.state.proxies = Proxies(settings.trusted_proxies)
    app.add_exception_handler(RequestValidationError, _invalid_request)
    # The last one added is the outermost.
    app.add_middleware(_Guard)
    app.add_middleware(_Shell)
    for module in (setup, auth, health):
        app.include_router(module.router)
    return app


def run(settings: Settings | None = None, host: str = "0.0.0.0") -> None:
    """The web process: serves until SIGTERM or Ctrl+C."""
    settings = settings or Settings()
    configure_logging()
    uvicorn.run(
        create_app(settings),
        host=host,
        port=settings.port,
        log_config=None,
        # Uvicorn would otherwise believe forwarded headers from this machine by itself.
        proxy_headers=False,
        server_header=False,
    )
