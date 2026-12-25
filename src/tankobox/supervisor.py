"""``tankobox serve``: upgrades the database, then keeps the web and worker processes running.

Each process leads a process group of its own, which its ``unar`` and ``djxl`` belong to, so
that whatever it leaves behind can be killed.
"""

import logging
import os
import signal
import subprocess
import sys
import tempfile
import time
from collections import deque
from collections.abc import Iterator, Sequence
from contextlib import suppress
from pathlib import Path

from sqlalchemy.exc import OperationalError

from tankobox.config import Settings
from tankobox.infrastructure.db import make_engine, upgrade
from tankobox.logs import configure_logging
from tankobox.signals import noting_signals

log = logging.getLogger(__name__)

# The wait before a restart doubles with each one still inside the window.
_MAX_DELAY = 8.0
_POLL_SECONDS = 0.05
# How long to wait for killed processes to disappear before leaving them to the system.
_REAP_SECONDS = 5.0
# How long a replacement waits for that before the wait is reported.
_STUCK_SECONDS = 5.0
_ACCESS = "Give the user set by PUID and PGID"


def _states(group: int) -> Iterator[bytes]:
    """The state of each process in a group, on Linux."""
    for stat in Path("/proc").glob("[0-9]*/stat"):
        try:
            text = stat.read_bytes()
        except OSError:
            continue
        # The name, in brackets, may hold anything. After it come the state, parent and group.
        state, _, leader = text.rpartition(b")")[2].split()[:3]
        if int(leader) == group:
            yield state


def _kill_group(group: int) -> bool:
    """Kills what is left of a process group. False once nothing in it is running.

    A process that has ended and that nobody has reaped yet keeps its group in being, but runs
    nothing. It is not waited for, or a system that never reaps would keep a replacement away.
    """
    try:
        os.killpg(group, signal.SIGKILL)
    except ProcessLookupError:
        return False
    except PermissionError:
        # macOS refuses to signal a group that holds only ended processes. Linux refuses one
        # in which nothing may be signalled by us, though it may well be running.
        if sys.platform != "linux":
            return False
        # Where nothing of the group can be seen either, as with /proc mounted hidepid=2, it
        # counts as gone: it could not be told from an empty one, and waiting would keep the
        # replacement away for good.
    return sys.platform != "linux" or any(state not in (b"Z", b"X") for state in _states(group))


def _group_gone(group: int) -> bool:
    """Kills what is left of a group whose leader has been waited for."""
    # Orphans are handed to us if we are the first process of a container, and are reaped here.
    with suppress(ChildProcessError):
        while os.waitpid(-group, os.WNOHANG) != (0, 0):
            pass
    return not _kill_group(group)


def _how_it_ended(code: int) -> str:
    if code >= 0:
        return f"exited with code {code}"
    try:
        return f"was killed by {signal.Signals(-code).name}"
    except ValueError:
        return f"was killed by signal {-code}"


class _Child:
    def __init__(self, name: str, command: Sequence[str]) -> None:
        self.name = name
        self.command = list(command)
        self.process: subprocess.Popen[bytes] | None = None
        # The group of a process that has ended, until nothing is left of it.
        self.leftover: int | None = None
        self.ended_at = 0.0
        self.stuck_reported = False
        self.restarts: deque[float] = deque()
        self.start_at = 0.0

    def start(self) -> None:
        self.process = subprocess.Popen(self.command, start_new_session=True)

    def ended(self) -> int | None:
        """The exit code, once, when the process has ended."""
        if self.process is None or (code := self.process.poll()) is None:
            return None
        self.leftover, self.process = self.process.pid, None
        self.ended_at, self.stuck_reported = time.monotonic(), False
        return code


def _wait_until(deadline: float, children: Sequence[_Child]) -> None:
    while time.monotonic() < deadline and any(
        child.process is not None and child.process.poll() is None for child in children
    ):
        time.sleep(_POLL_SECONDS)


def _stop(children: Sequence[_Child], stop_seconds: float) -> None:
    """Asks each process to stop, and kills what is left of it after ``stop_seconds``."""
    for child in children:
        if child.process is not None:
            child.process.terminate()
    _wait_until(time.monotonic() + stop_seconds, children)
    for child in children:
        if child.process is None:
            continue
        if child.process.poll() is None:
            log.warning(
                "the %s process did not stop within %g s and was killed", child.name, stop_seconds
            )
        _kill_group(child.process.pid)
        child.process.wait()
        child.ended()
    deadline = time.monotonic() + _REAP_SECONDS
    for child in children:
        while child.leftover is not None and not _group_gone(child.leftover):
            if time.monotonic() > deadline:
                log.warning("part of the %s process could not be killed", child.name)
                break
            time.sleep(_POLL_SECONDS)


def supervise(
    commands: dict[str, list[str]],
    max_restarts: int = 5,
    window_seconds: float = 60,
    *,
    stop_seconds: float = 20,
    first_delay: float = 0.5,
    received: list[int] | None = None,
) -> int:
    """Runs each command and restarts any that ends, until SIGTERM or SIGINT.

    Returns 0 once a signal has stopped them all, and 1 when one of them has ended again after
    ``max_restarts`` restarts within ``window_seconds``. ``received`` is for a caller that was
    already collecting signals, so that none is lost in between.
    """
    if received is None:
        with noting_signals() as noted:
            return supervise(
                commands,
                max_restarts,
                window_seconds,
                stop_seconds=stop_seconds,
                first_delay=first_delay,
                received=noted,
            )
    children = [_Child(name, command) for name, command in commands.items()]
    try:
        while True:
            for child in children:
                if received:
                    return 0
                now = time.monotonic()
                if (code := child.ended()) is not None:
                    log.error("the %s process %s", child.name, _how_it_ended(code))
                    while child.restarts and now - child.restarts[0] > window_seconds:
                        child.restarts.popleft()
                    if len(child.restarts) >= max_restarts:
                        log.error(
                            "the %s process keeps failing, so Tankobox is stopping", child.name
                        )
                        return 1
                    child.start_at = now + min(first_delay * 2 ** len(child.restarts), _MAX_DELAY)
                    child.restarts.append(now)
                if child.leftover is not None:
                    if _group_gone(child.leftover):
                        child.leftover = None
                    elif not child.stuck_reported and now - child.ended_at > _STUCK_SECONDS:
                        child.stuck_reported = True
                        log.warning(
                            "something the %s process left running cannot be killed, so it is not"
                            " started again until that ends",
                            child.name,
                        )
                # Never two of one kind at once: two workers would both run jobs.
                if child.process is None and child.leftover is None and now >= child.start_at:
                    child.start()
            time.sleep(_POLL_SECONDS)
    finally:
        _stop(children, stop_seconds)


def _config_problem(settings: Settings) -> str | None:
    """Why the database could not be kept in the configuration folder."""
    try:
        with tempfile.TemporaryFile(dir=settings.config_dir):
            pass
    except OSError as error:
        return (
            f"Tankobox cannot write to {settings.config_dir}: {error.strerror}. {_ACCESS}"
            " write access to it."
        )
    database = settings.database_path
    if database.exists() and not os.access(database, os.R_OK | os.W_OK):
        return f"Tankobox cannot write to {database}. {_ACCESS} write access to it."
    return None


def _upgrade_database(settings: Settings) -> bool:
    if problem := _config_problem(settings):
        log.error("%s Nothing was started.", problem)
        return False
    engine = make_engine(settings.database_path)
    try:
        upgrade(engine)
    except OperationalError as error:
        # A full disk or a lock, which a traceback would add nothing to.
        log.error("the database could not be upgraded, so nothing was started: %s", error.orig)
        return False
    except Exception:
        log.exception("the database could not be upgraded, so nothing was started")
        return False
    finally:
        engine.dispose()
    return True


def _may_not_read(folder: Path) -> str:
    return f"Tankobox may not read {folder}. {_ACCESS} read access to it."


def _check_libraries(libraries: Path) -> None:
    """Says at start what would otherwise only show up as a library that is offline."""
    if not libraries.is_dir():
        log.warning("there is no folder at %s. Mount your comic folders there.", libraries)
        return
    try:
        folders = sorted(entry for entry in libraries.iterdir() if entry.is_dir())
    except PermissionError:
        log.warning(_may_not_read(libraries))
        return
    except OSError as error:
        log.warning("%s cannot be read: %s", libraries, error.strerror)
        return
    for folder in folders:
        if not os.access(folder, os.R_OK | os.X_OK):
            log.warning(_may_not_read(folder))


def serve(settings: Settings | None = None, *, received: list[int] | None = None) -> int:
    """Upgrades the database, then runs the web and worker processes until told to stop.

    ``received`` is for the command line, which collects signals from before this module is
    imported.
    """
    if received is None:
        with noting_signals() as noted:
            return serve(settings, received=noted)
    settings = settings or Settings()
    configure_logging()
    # Before either process: two that create a new database at once find it locked.
    if not _upgrade_database(settings):
        return 1
    _check_libraries(settings.libraries_dir)
    if received:
        log.info("told to stop while starting, so nothing was started")
        return 0
    command = [sys.executable, "-m", "tankobox.cli"]
    return supervise({name: [*command, name] for name in ("web", "worker")}, received=received)
