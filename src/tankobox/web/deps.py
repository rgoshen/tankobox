"""What the routes share: sign-in, trusted proxies, error bodies and the session cookie."""

import ipaddress
from typing import Annotated, Any
from urllib.parse import urlsplit

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel
from starlette.requests import HTTPConnection
from starlette.responses import Response

from tankobox.application.auth import SESSION_LIFETIME, AuthService, RateLimiter

SESSION_COOKIE = "tankobox_session"

Address = ipaddress.IPv4Address | ipaddress.IPv6Address
Network = ipaddress.IPv4Network | ipaddress.IPv6Network


class ErrorResponse(BaseModel):
    detail: str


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

    def _trusts(self, address: Address | None) -> bool:
        return address is not None and any(address in network for network in self._trusted)

    def _peer(self, connection: HTTPConnection) -> Address | None:
        return None if connection.client is None else _address(connection.client.host)

    def _forwarded(self, connection: HTTPConnection, name: str) -> list[str]:
        """The values of a forwarded header, empty unless the peer is trusted."""
        if not self._trusts(self._peer(connection)):
            return []
        values = connection.headers.getlist(name)
        return [part.strip() for part in ",".join(values).split(",")] if values else []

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
