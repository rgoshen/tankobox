"""JPEG XL, which Pillow cannot read, through libjxl's ``jxlinfo`` and ``djxl`` programs.

A file is untrusted. Its size is read from the header and checked before anything is decoded,
and only a still image is decoded: ``djxl`` holds every frame of anything else. The programs
run without a shell, on a copy under a name of ours, with a time limit and, on Linux, limits
on memory, on processor time and on the size of what they write. One ``djxl`` runs at a time.
"""

import errno
import functools
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from tankobox.application.ports.comics import (
    AbortedError,
    DecoderStoppedError,
    MissingToolError,
    UnpackTimeoutError,
    UnreadableComic,
)

DJXL = "djxl"
JXLINFO = "jxlinfo"
TIMEOUT = 60.0
# Address space. At the 40 MP limit, djxl 0.11.2 was measured to need at most 1024 MiB for
# 8-bit pages (lossless RGBA) and 1324 MiB for 16-bit RGB. It also bounds what a header can't
# show, such as a single layer far larger than the image. A 40 MP 16-bit RGBA image doesn't fit,
# and is shown as a placeholder.
MEMORY_BYTES = 1536 * 1024**2
MAX_OUTPUT_BYTES = 512 * 1024**2
# A header is a few lines. More than this is a file made to say a lot.
_MAX_HEADER_BYTES = 64 * 1024
# Less than this left after a failure means the disk was the trouble.
_MIN_FREE_BYTES = 16 * 1024**2
_POLL_SECONDS = 0.1
# Signals that djxl does not bring on itself, the first being the kernel's when out of memory.
_FROM_OUTSIDE = (signal.SIGKILL, signal.SIGTERM, signal.SIGINT, signal.SIGHUP)
# Held while ``djxl`` runs, by whichever ``Jxl`` of this process.
_decoding = threading.Lock()

# A bare codestream, or one in a container.
_SIGNATURES = (b"\xff\x0a", b"\x00\x00\x00\x0cJXL \r\n\x87\n")
# A file in a container is announced on a line before.
_IMAGE = re.compile(rb"^JPEG XL image, (\d+)x(\d+),", re.MULTILINE)
# What ``jxlinfo`` says of anything that has more than one picture to hold.
_MOVES = re.compile(rb"^(JPEG XL animation|Animation|\s*(frame|layer):)", re.MULTILINE)
_ORIENTATION = re.compile(rb"^Orientation: (\d)", re.MULTILINE)


def is_jxl(data: bytes) -> bool:
    return data.startswith(_SIGNATURES)


def version() -> str:
    """The version of ``djxl``, asked for until it has told."""
    try:
        return _told_version()
    except LookupError, OSError, subprocess.SubprocessError:
        return "unknown"


# Only what is returned is kept, so a failure is not.
@functools.cache
def _told_version() -> str:
    program = shutil.which(DJXL)
    if program is None:
        return "none"
    told = subprocess.run([program, "--version"], capture_output=True, timeout=10, check=False)
    found = re.search(rb"\bv(\d+(\.\d+)+)", told.stdout)
    if found is None:
        raise LookupError("djxl did not tell its version")
    return found[1].decode()


def _check_room(directory: str) -> None:
    if shutil.disk_usage(directory).free < _MIN_FREE_BYTES:
        raise DecoderStoppedError("there is no room left for temporary files")


@dataclass(frozen=True)
class JxlHeader:
    # As shown, after the orientation, which ``djxl`` applies.
    width: int
    height: int


class Jxl:
    """Runs the programs. Safe to use from several threads; ``abort`` stops them all for good.

    ``stopped`` says that the caller no longer wants what it asked for.
    """

    def __init__(self, stopped: Callable[[], bool] = lambda: False) -> None:
        self._stopped = stopped
        self._lock = threading.Lock()
        self._running: set[subprocess.Popen[bytes]] = set()
        self._aborted = False

    def abort(self) -> None:
        with self._lock:
            self._aborted = True
            for process in self._running:
                process.kill()

    def header(self, data: bytes) -> JxlHeader:
        """Raises ``UnreadableComic`` unless the file is shown to be a whole, still image."""
        with self._working(data) as (directory, source):
            told = Path(directory, "header.txt")
            with told.open("wb") as output:
                self._run([JXLINFO, str(source)], output.fileno())
            with told.open("rb") as file:
                text = file.read(_MAX_HEADER_BYTES + 1)
        # ``jxlinfo`` exits with 0 whatever it was given, so only what it says counts.
        if len(text) > _MAX_HEADER_BYTES:
            raise UnreadableComic("its header is too long to check")
        if _MOVES.search(text):
            raise UnreadableComic("animated or layered JPEG XL images are not supported")
        found = _IMAGE.search(text)
        if found is None:
            raise UnreadableComic("it is not a whole JPEG XL image")
        width, height = int(found[1]), int(found[2])
        turned = _ORIENTATION.search(text)
        if turned is not None and int(turned[1]) >= 5:
            width, height = height, width
        if not width or not height:
            raise UnreadableComic("it is not a whole JPEG XL image")
        return JxlHeader(width, height)

    def to_png(self, data: bytes, max_pixels: int) -> bytes:
        """The image as a PNG, unless it moves or holds more than ``max_pixels``."""
        header = self.header(data)
        if header.width * header.height > max_pixels:
            raise UnreadableComic("the image is too large to decode")
        with self._turn(), self._working(data) as (directory, source):
            made = Path(directory, "page.png")
            try:
                self._run([DJXL, "--quiet", "--num_threads", "2", str(source), str(made)], None)
            except UnreadableComic:
                _check_room(directory)
                raise
            # Where there is no limit on what is written, it is checked afterwards.
            if not made.is_file() or made.stat().st_size > MAX_OUTPUT_BYTES:
                _check_room(directory)
                raise UnreadableComic("the image could not be decoded")
            return made.read_bytes()

    @contextmanager
    def _working(self, data: bytes) -> Iterator[tuple[str, Path]]:
        """A temporary folder holding a copy of the image."""
        try:
            with tempfile.TemporaryDirectory(prefix="tankobox-jxl-") as directory:
                _check_room(directory)
                source = Path(directory, "page.jxl")
                source.write_bytes(data)
                yield directory, source
        except OSError as error:
            if error.errno != errno.ENOSPC:
                raise
            raise DecoderStoppedError("there is no room left for temporary files") from error

    @contextmanager
    def _turn(self) -> Iterator[None]:
        while not _decoding.acquire(timeout=_POLL_SECONDS):
            self._check_aborted()
        try:
            yield
        finally:
            _decoding.release()

    def _check_aborted(self) -> None:
        if self._aborted or self._stopped():
            raise AbortedError("decoding was stopped")

    def _run(self, command: list[str], output: int | None) -> None:
        self._check_aborted()
        program = shutil.which(command[0])
        if program is None:
            raise MissingToolError(f"{command[0]} is not installed, so JPEG XL can't be read")
        command = [program, *command[1:]]
        if sys.platform == "linux":
            limiter = shutil.which("prlimit")
            if limiter is None:
                raise MissingToolError("prlimit is not installed, so JPEG XL can't be read")
            command = [
                limiter,
                f"--as={MEMORY_BYTES}",
                f"--fsize={MAX_OUTPUT_BYTES}",
                # Ends it even if this process is killed and can no longer do so.
                f"--cpu={max(1, int(TIMEOUT)) * 2}",
                "--core=0",
                "--",
                *command,
            ]
        with self._lock:
            self._check_aborted()
            process = subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL if output is None else output,
                stderr=subprocess.DEVNULL,
                env={"PATH": os.environ.get("PATH", os.defpath)},
            )
            self._running.add(process)
        try:
            code = self._wait(process)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            with self._lock:
                self._running.discard(process)
        self._check_aborted()
        if code < 0 and -code in _FROM_OUTSIDE:
            raise DecoderStoppedError(f"the decoder was stopped by signal {-code}")
        if code != 0:
            raise UnreadableComic("the image could not be decoded")

    def _wait(self, process: subprocess.Popen[bytes]) -> int:
        deadline = time.monotonic() + TIMEOUT
        while True:
            try:
                return process.wait(_POLL_SECONDS)
            except subprocess.TimeoutExpired as error:
                self._check_aborted()
                if time.monotonic() > deadline:
                    raise UnpackTimeoutError from error
