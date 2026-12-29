"""What the routes share: sign-in, trusted proxies, error bodies and the session cookie."""

import ipaddress
import logging
import threading
from collections.abc import Callable
from typing import Annotated, Any
from urllib.parse import urlsplit

from anyio import CapacityLimiter, to_thread
from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel
from starlette.requests import HTTPConnection
from starlette.responses import Response

from tankobox.application.auth import SESSION_LIFETIME, AuthService, RateLimiter

log = logging.getLogger(__name__)

SESSION_COOKIE = "tankobox_session"
BODY_LIMIT_ATTRIBUTE = "max_body_bytes"

_FORWARDED_HEADERS = ("x-forwarded-for", "x-forwarded-proto", "x-forwarded-host")
# How many different untrusted senders of those headers are reported.
_MAX_PEERS_WARNED = 10

# How many Argon2 hashes may run at once, each using 64 MiB, and how many may wait or run.
_HASHES_AT_ONCE = 2
_HASHES_PENDING = 8

Address = ipaddress.IPv4Address | ipaddress.IPv6Address
Network = ipaddress.IPv4Network | ipaddress.IPv6Network


def allow_body[F: Callable[..., Any]](size: int) -> Callable[[F], F]:
    """Lets a route take a request body of up to ``size`` bytes. Put it under the route."""

    def mark(endpoint: F) -> F:
        setattr(endpoint, BODY_LIMIT_ATTRIBUTE, size)
        return endpoint

    return mark


class Busy(HTTPException):
    def __init__(self) -> None:
        super().__init__(503, "Tankobox is busy. Try again shortly.", {"Retry-After": "5"})


class HashingSlots:
    """Runs Argon2 work on other threads, a few at a time, with a short queue.

    Use it from the event loop only.
    """

    def __init__(self) -> None:
        self._limiter = CapacityLimiter(_HASHES_AT_ONCE)
        self.pending = 0

    async def run[T](self, work: Callable[[], T]) -> T:
        if self.pending >= _HASHES_PENDING:
            raise Busy
        self.pending += 1
        try:
            return await to_thread.run_sync(work, limiter=self._limiter)
        finally:
            self.pending -= 1


class ErrorResponse(BaseModel):
    detail: str


class CodedErrorResponse(ErrorResponse):
    # Stable, for the web app to translate.
    code: str


class MaybeCodedErrorResponse(ErrorResponse):
    # A stable code, where the server gives one: some refusals carry it and some do not.
    code: str | None = None


def coded_errors(*statuses: int) -> dict[int | str, dict[str, Any]]:
    """Like ``errors``, for answers that also carry a ``code``."""
    return {status: {"model": CodedErrorResponse} for status in statuses}


def maybe_coded_errors(*statuses: int) -> dict[int | str, dict[str, Any]]:
    """Like ``coded_errors``, for routes whose refusals do not all carry a ``code``."""
    return {status: {"model": MaybeCodedErrorResponse} for status in statuses}


def errors(*statuses: int) -> dict[int | str, dict[str, Any]]:
    """Describes a route's error answers in the OpenAPI schema."""
    return {status: {"model": ErrorResponse} for status in statuses}


def _address(text: str) -> Address | None:
    try:
        address = ipaddress.ip_address(text)
    except ValueError:
        return None
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        return address.ipv4_mapped
    return address


def _network(text: str) -> Network:
    network = ipaddress.ip_network(text, strict=False)
    if isinstance(network, ipaddress.IPv6Network) and network.prefixlen >= 96:
        mapped = network.network_address.ipv4_mapped
        if mapped is not None:
            return ipaddress.IPv4Network((mapped, network.prefixlen - 96))
    return network


class Proxies:
    """Reads ``X-Forwarded-*`` headers, but only when a trusted proxy sent the request."""

    def __init__(self, trusted: list[str]) -> None:
        self._trusted = [_network(entry) for entry in trusted]
        self._warned: set[str] = set()
        self._lock = threading.Lock()

    def _trusts(self, address: Address | None) -> bool:
        return address is not None and any(address in network for network in self._trusted)

    def _peer(self, connection: HTTPConnection) -> Address | None:
        return None if connection.client is None else _address(connection.client.host)

    def _forwarded(self, connection: HTTPConnection, name: str) -> list[str]:
        """The values of a forwarded header, empty unless the peer is trusted."""
        peer = self._peer(connection)
        if not self._trusts(peer):
            if any(header in connection.headers for header in _FORWARDED_HEADERS):
                self._warn_untrusted(str(peer))
            return []
        values = connection.headers.getlist(name)
        return [part.strip() for part in ",".join(values).split(",")] if values else []

    def _warn_untrusted(self, peer: str) -> None:
        with self._lock:
            if peer in self._warned or len(self._warned) >= _MAX_PEERS_WARNED:
                return
            self._warned.add(peer)
        log.warning(
            "Ignoring forwarded headers from %s, which is not a trusted proxy. If it is your"
            " reverse proxy, add it to TANKOBOX_TRUSTED_PROXIES: until then everyone behind it"
            " shares one login limit.",
            peer,
        )

    def client_address(self, connection: HTTPConnection) -> Address | None:
        address = self._peer(connection)
        # From the right: each proxy appends the address it was called from, so only the
        # entries up to the first untrusted one can be believed.
        for entry in reversed(self._forwarded(connection, "x-forwarded-for")):
            hop = _address(entry)
            if hop is None:
                break
            address = hop
            if not self._trusts(hop):
                break
        return address

    def is_https(self, connection: HTTPConnection) -> bool:
        if connection.url.scheme == "https":
            return True
        return "https" in (
            value.lower() for value in self._forwarded(connection, "x-forwarded-proto")
        )

    def host(self, connection: HTTPConnection) -> str:
        """The host the browser asked for."""
        forwarded = self._forwarded(connection, "x-forwarded-host")
        return forwarded[0] if forwarded else connection.headers.get("host", "")

    def origin_allowed(self, connection: HTTPConnection) -> bool:
        """True unless an ``Origin`` header names somewhere other than the host."""
        origins = connection.headers.getlist("origin")
        if not origins:
            return True
        if len(origins) > 1 or "://" not in origins[0]:
            return False
        origin = _host_and_port(origins[0])
        return origin is not None and origin == _host_and_port("//" + self.host(connection))


def _host_and_port(url: str) -> tuple[str, int | None] | None:
    """Leaves out the scheme, and so the ports that are a scheme's default."""
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError:
        return None
    if not parts.hostname or "@" in parts.netloc:
        return None
    return parts.hostname, None if port in (80, 443) else port


def rate_key(address: Address | None) -> str:
    """What login attempts are counted by. One IPv6 customer usually has a whole /64."""
    if isinstance(address, ipaddress.IPv6Address):
        return str(ipaddress.IPv6Network((int(address), 64), strict=False))
    return "unknown" if address is None else str(address)


def get_auth(request: Request) -> AuthService:
    auth: AuthService = request.app.state.auth
    return auth


def get_limiter(request: Request) -> RateLimiter:
    limiter: RateLimiter = request.app.state.limiter
    return limiter


Auth = Annotated[AuthService, Depends(get_auth)]
Limiter = Annotated[RateLimiter, Depends(get_limiter)]


def require_admin(request: Request) -> str:
    """The signed-in admin's username.

    The application already refuses every other request under /api that has no session.
    """
    username: str | None = getattr(request.state, "admin", None)
    if username is None:
        raise HTTPException(401, "Sign in first.")
    return username


Admin = Annotated[str, Depends(require_admin)]


def _cookie_options(request: HTTPConnection) -> dict[str, Any]:
    proxies: Proxies = request.app.state.proxies
    return {"httponly": True, "samesite": "lax", "secure": proxies.is_https(request)}


def set_session_cookie(request: HTTPConnection, response: Response, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=int(SESSION_LIFETIME.total_seconds()),
        **_cookie_options(request),
    )


def clear_session_cookie(request: HTTPConnection, response: Response) -> None:
    response.delete_cookie(SESSION_COOKIE, **_cookie_options(request))
