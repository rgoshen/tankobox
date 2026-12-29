"""Builds the FastAPI application, and runs it with uvicorn.

Everything under /api needs a session unless it is listed in ``PUBLIC``. That is enforced
around the whole application rather than route by route, so a route or mounted application
added later is protected without saying so.

Everything outside /api is the built web app, which is public: it holds no data of its own.
"""

import asyncio
import logging
import sys
import threading
import time
from collections.abc import AsyncIterator, Iterable
from contextlib import asynccontextmanager, suppress
from functools import partial
from importlib.metadata import version
from types import FrameType

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from starlette._utils import get_route_path
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import HTTPConnection
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from tankobox.application.auth import AuthService, RateLimiter
from tankobox.application.catalog import CatalogError, CatalogService
from tankobox.application.folder_change import FolderChange
from tankobox.application.image_errors import DiskFullError, ImageError
from tankobox.application.images import CACHE_BYTES, ImageService
from tankobox.application.jobs import JobQueue
from tankobox.application.libraries import LibraryError, LibraryService
from tankobox.application.ports.unit_of_work import DatabaseBusy, DatabaseFull
from tankobox.config import Settings
from tankobox.infrastructure.archives import open_comic
from tankobox.infrastructure.db import make_engine, session_factory
from tankobox.infrastructure.image_drawing import CoverFiles, PillowDrawing
from tankobox.infrastructure.jxl import Jxl
from tankobox.infrastructure.library_folders import LocalLibraryFolders
from tankobox.infrastructure.page_cache import PageCache
from tankobox.infrastructure.storage import storage_for
from tankobox.infrastructure.unit_of_work import SqliteUnitOfWork
from tankobox.logs import configure_logging
from tankobox.web.deps import (
    BODY_LIMIT_ATTRIBUTE,
    SESSION_COOKIE,
    HashingSlots,
    Proxies,
    coded_errors,
    set_session_cookie,
)
from tankobox.web.events import EventHub
from tankobox.web.routes import (
    about,
    auth,
    comics,
    folder_change,
    health,
    images,
    jobs,
    libraries,
    setup,
)

log = logging.getLogger(__name__)

PUBLIC = frozenset(
    {
        ("GET", "/api/setup"),
        ("POST", "/api/setup"),
        ("POST", "/api/login"),
        ("GET", "/api/health"),
        ("HEAD", "/api/health"),
    }
)
# Methods that change nothing. Every other one must prove it came from our own pages.
_SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS", "TRACE"})

# A route that needs more says so with ``allow_body``.
_MAX_BODY_BYTES = 64 * 1024

# The built web app loads nothing from anywhere else. Vite inlines small assets as data: URLs.
_SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data: blob:; font-src 'self' data:; "
        "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    # For browsers that do not know frame-ancestors.
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "same-origin",
}

# Vite names these after their contents, so a copy of one never goes out of date.
_ASSETS = "/assets/"
_KEEP = "public, max-age=31536000, immutable"

_FAILED_MESSAGE = "Something went wrong. The log has the details."


def _api_path(scope: Scope) -> str | None:
    """The path as the router sees it, if it is under /api."""
    # The router's own function, so that the two can't disagree about a root path.
    path = get_route_path(scope)
    return path if path == "/api" or path.startswith("/api/") else None


def _refusal(status: int, detail: str) -> JSONResponse:
    return JSONResponse({"detail": detail}, status)


def _busy() -> JSONResponse:
    return JSONResponse(
        {"detail": "The server is busy. Try again.", "code": "database_busy"},
        503,
        {"Retry-After": "1"},
    )


def _full() -> JSONResponse:
    # In the words the image routes use.
    return JSONResponse(
        {"detail": DiskFullError.detail, "code": DiskFullError.code}, DiskFullError.status
    )


class _Throttle:
    """Lets a few events through per period, so strangers can't fill the log."""

    def __init__(self, limit: int = 5, period: float = 600.0) -> None:
        self._limit = limit
        self._period = period
        self._started = -period
        self._count = 0
        self._lock = threading.Lock()

    def allow(self) -> bool:
        with self._lock:
            now = time.monotonic()
            if now - self._started >= self._period:
                self._started, self._count = now, 0
            self._count += 1
            return self._count <= self._limit


def _log_refused_origin(connection: HTTPConnection, proxies: Proxies) -> None:
    if not connection.scope["app"].state.origin_log.allow():
        return
    # Quoted and cut short, as both come from whoever sent the request.
    log.warning(
        "Refused a request from the origin %.200r: the host asked for was %.200r. Behind a"
        " reverse proxy, have it pass Host on, or add it to TANKOBOX_TRUSTED_PROXIES.",
        connection.headers.get("origin"),
        proxies.host(connection),
    )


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
            allowed = connection.headers.get("x-tankobox") == "1"
            if allowed and not proxies.origin_allowed(connection):
                _log_refused_origin(connection, proxies)
                allowed = False
            if not allowed:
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


class _BodyTooLarge(HTTPException):
    """An ``HTTPException``, so that it is answered like any other refusal and not logged."""

    def __init__(self) -> None:
        super().__init__(413, "The request body is too large.")


def _limited(scope: Scope, receive: Receive) -> Receive:
    """Refuses to read more of a request body than the route allows."""
    declared = Headers(scope=scope).get("content-length", "")
    received = 0

    async def wrapped() -> Message:
        nonlocal received
        # Asked for each time: the route, and so its limit, is only known after routing.
        limit = getattr(scope.get("endpoint"), BODY_LIMIT_ATTRIBUTE, _MAX_BODY_BYTES)
        if declared.isdecimal() and int(declared) > limit:
            raise _BodyTooLarge
        message = await receive()
        if message["type"] == "http.request":
            received += len(message.get("body", b""))
            if received > limit:
                raise _BodyTooLarge
        return message

    return wrapped


class _Shell:
    """The outermost of our layers: security headers, the body limit, and no error details.

    FastAPI's own ``max_body_size`` isn't used, as it answers outside this layer.
    """

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        started = False
        is_api = _api_path(scope) is not None
        is_asset = get_route_path(scope).startswith(_ASSETS)
        if is_api or is_asset:
            # The web app is also served for any other path a browser navigates to. Without
            # this, an unknown path under /api or a missing asset would look like a page instead
            # of being a 404, and the page would be kept as long as an asset.
            scope["headers"] = [(name, v) for name, v in scope["headers"] if name != b"accept"]

        async def send_with_headers(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                headers = MutableHeaders(scope=message)
                for name, value in _SECURITY_HEADERS.items():
                    headers.setdefault(name, value)
                if is_asset and message["status"] in (200, 304):
                    cache = _KEEP
                elif is_api or is_asset:
                    cache = "no-store"
                else:
                    # The page names the assets, so it is checked each time.
                    cache = "no-cache"
                headers.setdefault("Cache-Control", cache)
            await send(message)

        try:
            await self._app(scope, _limited(scope, receive), send_with_headers)
        except Exception as error:
            # Here, so that it covers every route and the guard's own queries alike.
            if not started and isinstance(error, DatabaseBusy):
                log.warning("the database was locked, so a request was turned away")
                await _busy()(scope, receive, send_with_headers)
                return
            if not started and isinstance(error, DatabaseFull):
                log.warning("the database could not be written: the disk is full")
                await _full()(scope, receive, send_with_headers)
                return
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
    # The web app's types are generated from these, so they are the function names.
    return route.name


@asynccontextmanager
async def _lifespan(app: FastAPI) -> AsyncIterator[None]:
    service: AuthService = app.state.auth
    service.purge_expired()
    if app.state.web_missing is not None:
        log.warning(
            "The web app is not built: there is no index.html in %s. Build it with"
            " `pnpm --dir web build`, or set TANKOBOX_WEB_DIR. The API still works.",
            app.state.web_missing,
        )
    if code := service.issue_setup_code():
        # The one secret that is logged: it is how the owner proves the server is theirs.
        log.info("No admin account yet. Setup code: %s", code)
    events: EventHub = app.state.events
    polling = asyncio.create_task(events.run())
    try:
        yield
    finally:
        events.stop()
        await polling
        images_service: ImageService = app.state.images
        await run_in_threadpool(images_service.close)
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
        # ``_Shell`` can give these answers to any request under /api. A route with one of its
        # own for either status describes that instead.
        responses=coded_errors(503, 507),
    )
    app.state.engine = make_engine(settings.database_path)
    app.state.sessions = session_factory(app.state.engine)
    uow = SqliteUnitOfWork(app.state.sessions)
    app.state.auth = AuthService(uow)
    app.state.queue = JobQueue(uow)
    folders = LocalLibraryFolders(settings.libraries_dir)
    storages = partial(storage_for, libraries_dir=settings.libraries_dir)
    app.state.libraries = LibraryService(uow, app.state.queue, folders)
    app.state.folder_change = FolderChange(uow, app.state.queue, folders, storages)
    app.state.catalog = CatalogService(uow)
    app.state.events = EventHub(
        partial(jobs.read_events, app.state.queue, app.state.libraries, app.state.auth)
    )
    jxl = Jxl()
    app.state.images = ImageService(
        uow,
        app.state.queue,
        cache=PageCache(settings.config_dir / "cache" / "pages", CACHE_BYTES),
        covers=CoverFiles(settings.config_dir),
        drawing=PillowDrawing(jxl),
        jxl=jxl,
        open_comic=open_comic,
        storages=storages,
    )
    app.state.limiter = RateLimiter()
    app.state.hashing = HashingSlots()
    app.state.origin_log = _Throttle()
    app.state.database_ok = True
    app.state.proxies = Proxies(settings.trusted_proxies)
    app.add_exception_handler(RequestValidationError, _invalid_request)
    app.add_exception_handler(LibraryError, libraries.library_error)
    app.add_exception_handler(ImageError, images.image_error)
    app.add_exception_handler(CatalogError, comics.catalog_error)
    # The last one added is the outermost.
    app.add_middleware(_Guard)
    app.add_middleware(_Shell)
    for module in (setup, auth, libraries, folder_change, comics, images, jobs, about, health):
        app.include_router(module.router)
    app.state.web_missing = None
    if (settings.web_dir / "index.html").is_file():
        # Only looked at when no route above matches. A path the browser navigates to gets the
        # page, which does its own routing; a missing file is a 404.
        app.frontend("/", directory=settings.web_dir, fallback="index.html")
    else:
        app.state.web_missing = settings.web_dir
    return app


SHUTDOWN_SECONDS = 3


class _Server(uvicorn.Server):
    """Ends the event streams as soon as it is told to stop.

    Uvicorn waits for open requests to finish before it shuts the application down, and these
    would otherwise never do so.
    """

    def __init__(self, config: uvicorn.Config, events: EventHub) -> None:
        super().__init__(config)
        self._events = events
        events.abort = self._abort

    def _abort(self, client: object) -> None:
        for connection in list(self.server_state.connections):
            if client is not None and getattr(connection, "client", None) == client:
                # Drops what is waiting to be sent, unlike close().
                connection.transport.abort()

    def handle_exit(self, sig: int, frame: FrameType | None) -> None:
        self._events.stop()
        super().handle_exit(sig, frame)


def run(settings: Settings | None = None, host: str = "0.0.0.0") -> None:
    """The web process: serves until SIGTERM or Ctrl+C."""
    settings = settings or Settings()
    configure_logging()
    app = create_app(settings)
    config = uvicorn.Config(
        app,
        host=host,
        port=settings.port,
        log_config=None,
        # Uvicorn would otherwise believe forwarded headers from this machine by itself.
        proxy_headers=False,
        server_header=False,
        # Uvicorn waits for open requests before the app is closed, which is what stops the
        # programs they wait on. Docker kills a container ten seconds after asking it to stop.
        timeout_graceful_shutdown=SHUTDOWN_SECONDS,
    )
    server = _Server(config, app.state.events)
    with suppress(KeyboardInterrupt):
        server.run()
    if not server.started:
        sys.exit(3)
