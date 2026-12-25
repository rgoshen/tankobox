"""Collecting the signals that ask a process to stop.

Only the standard library is imported here, so that ``tankobox serve`` can collect them before
it imports anything that takes long.
"""

import signal
from collections.abc import Iterator
from contextlib import contextmanager
from types import FrameType


@contextmanager
def noting_signals() -> Iterator[list[int]]:
    """Collects SIGTERM and SIGINT, to be acted on where that is safe."""
    received: list[int] = []

    def note(signum: int, frame: FrameType | None) -> None:
        received.append(signum)

    previous = {number: signal.signal(number, note) for number in (signal.SIGTERM, signal.SIGINT)}
    try:
        yield received
    finally:
        for number, handler in previous.items():
            signal.signal(number, handler)
