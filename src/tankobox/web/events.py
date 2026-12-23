"""Live updates, as server-sent events.

One task reads the database for the whole process, and only while someone is listening. A stream
keeps nothing but what it last sent: when it is ready for more, it is given the difference from
the latest reading, so a slow reader misses steps in between rather than piling them up.
"""

import asyncio
import logging
from collections.abc import Callable, Collection
from dataclasses import dataclass

import anyio
from fastapi.sse import KEEPALIVE_COMMENT, format_sse_event
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse, Response
from starlette.types import Message, Receive, Scope, Send

log = logging.getLogger(__name__)

POLL_SECONDS = 1.0
KEEPALIVE_SECONDS = 15.0
# A reader that takes no more for this long is given up on.
SEND_SECONDS = 10.0
MAX_STREAMS = 20

# How often waiting looks whether the server is stopping, which a signal can only note.
_STEP_SECONDS = 0.1
_RETRY = b"retry: 5000\n\n"
_TIMED_OUT = object()


@dataclass(frozen=True)
class Entry:
    """One job or library as it is sent, in JSON."""

    data: str
    # Whether its going would be news. A finished job just drops out of the newest.
    active: bool = True


@dataclass(frozen=True)
class Reading:
    jobs: dict[int, Entry]
    libraries: dict[int, Entry]
    # The hashes of the sessions that are still good.
    sessions: frozenset[str]


@dataclass(frozen=True)
class _Snapshot:
    # Which poll this is, counted from when each began.
    number: int
    reading: Reading


# Given the ids of the unfinished jobs last seen, so that their ends are not missed.
Read = Callable[[Collection[int]], Reading]


class EventHub:
    """The latest reading, shared by every stream. Use it from the event loop only, except
    ``stop``."""

    def __init__(self, read: Read) -> None:
        self._read = read
        self.listeners = 0
        self.stopping = False
        # Closes the connection from an address at once, if the server can. ASGI has no way to
        # ask for that, so whatever runs the app provides it.
        self.abort: Callable[[object], None] = lambda client: None
        self._polls = 0
        self._latest: _Snapshot | None = None
        self._changed = asyncio.Event()

    def stop(self) -> None:
        """Ends every stream shortly. Only sets a flag, so a signal handler may call it."""
        self.stopping = True

    async def run(self) -> None:
        failing = False
        try:
            while not self.stopping:
                if not self.listeners:
                    self._latest = None
                    await self._pause(_STEP_SECONDS)
                    continue
                self._polls += 1
                number = self._polls
                watched = () if self._latest is None else self._unfinished(self._latest.reading)
                try:
                    reading = await run_in_threadpool(self._read, watched)
                except Exception:
                    # Once for each run of failures, not every second.
                    if not failing:
                        log.exception("the live updates could not be read")
                    failing = True
                else:
                    failing = False
                    self._latest = _Snapshot(number, reading)
                    self._wake()
                await self._pause(POLL_SECONDS)
        finally:
            self.stopping = True
            self._wake()

    def mark(self) -> int:
        """Readings numbered above this are of the database as it is from now on."""
        return self._polls

    async def after(self, number: int) -> _Snapshot | None:
        """The latest reading once there is one above ``number``, or None when stopping."""
        while not self.stopping:
            if self._latest is not None and self._latest.number > number:
                return self._latest
            await self._changed.wait()
        return None

    @staticmethod
    def _unfinished(reading: Reading) -> list[int]:
        return [job_id for job_id, entry in reading.jobs.items() if entry.active]

    def _wake(self) -> None:
        changed, self._changed = self._changed, asyncio.Event()
        changed.set()

    async def _pause(self, seconds: float) -> None:
        loop = asyncio.get_running_loop()
        until = loop.time() + seconds
        while not self.stopping and (left := until - loop.time()) > 0:
            await asyncio.sleep(min(left, _STEP_SECONDS))


def _changes(event: str, sent: dict[int, Entry], now: dict[int, Entry]) -> list[bytes]:
    """The events that bring ``sent`` to ``now``, which it is updated to."""
    chunks = [
        format_sse_event(event=event, data_str=entry.data)
        for key, entry in sorted(now.items())
        if sent.get(key) != entry
    ]
    chunks += [
        format_sse_event(event=event, data_str=f'{{"id":{key},"removed":true}}')
        for key, entry in sent.items()
        if key not in now and entry.active
    ]
    sent.clear()
    sent.update(now)
    return chunks


def _body(data: bytes, more: bool = True) -> Message:
    return {"type": "http.response.body", "body": data, "more_body": more}


async def _send(send: Send, message: Message) -> None:
    with anyio.fail_after(SEND_SECONDS):
        await send(message)


class EventStream(Response):
    """One client's stream. It ends when the client goes, its session ends, or the server
    stops."""

    media_type = "text/event-stream"

    def __init__(self, hub: EventHub, session: str) -> None:
        self._hub = hub
        self._session = session
        self.status_code = 200
        self.background = None
        # X-Accel-Buffering stops nginx holding events back.
        self.init_headers({"Cache-Control": "no-store", "X-Accel-Buffering": "no"})

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        hub = self._hub
        if hub.listeners >= MAX_STREAMS or hub.stopping:
            # The browser does not try again after this, and polls instead.
            refusal = JSONResponse(
                {"detail": "Too many live connections."}, 503, {"Retry-After": "30"}
            )
            await refusal(scope, receive, send)
            return
        hub.listeners += 1
        try:
            async with anyio.create_task_group() as tasks:

                async def watch() -> None:
                    while (await receive())["type"] != "http.disconnect":
                        pass
                    tasks.cancel_scope.cancel()

                tasks.start_soon(watch)
                try:
                    await self._stream(send)
                except TimeoutError:
                    log.info("a live connection was given up, as its reader stopped reading")
                    # Returning alone would leave it open for as long as the reader likes, as
                    # what is buffered for it is waited for. The abort is seen by ``watch``.
                    hub.abort(scope.get("client"))
                    await anyio.sleep(_STEP_SECONDS)
                tasks.cancel_scope.cancel()
        finally:
            hub.listeners -= 1

    async def _stream(self, send: Send) -> None:
        loop = asyncio.get_running_loop()
        start: Message = {
            "type": "http.response.start",
            "status": self.status_code,
            "headers": self.raw_headers,
        }
        number = self._hub.mark()
        await _send(send, start)
        await _send(send, _body(_RETRY))
        jobs: dict[int, Entry] = {}
        libraries: dict[int, Entry] = {}
        sent_at = loop.time()
        while True:
            snapshot: _Snapshot | object | None = _TIMED_OUT
            with anyio.move_on_after(max(0.0, sent_at + KEEPALIVE_SECONDS - loop.time())):
                snapshot = await self._hub.after(number)
            if snapshot is None:
                break
            chunks: list[bytes] = []
            if isinstance(snapshot, _Snapshot):
                if self._session not in snapshot.reading.sessions:
                    break
                number = snapshot.number
                chunks = _changes("library", libraries, snapshot.reading.libraries)
                chunks += _changes("job", jobs, snapshot.reading.jobs)
            if not chunks and loop.time() - sent_at >= KEEPALIVE_SECONDS:
                chunks = [KEEPALIVE_COMMENT]
            if chunks:
                await _send(send, _body(b"".join(chunks)))
                sent_at = loop.time()
        await _send(send, _body(b"", more=False))
