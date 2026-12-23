"""JPEG XL, which Pillow cannot read, through libjxl's ``jxlinfo`` and ``djxl`` programs.

A file is untrusted. Its size is read from the header and checked before anything is decoded,
and the programs run without a shell, on a copy under a name of ours, with a time limit and,
on Linux, limits on memory, on processor time and on the size of what they write.
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path

from tankobox.infrastructure.archives import (
    AbortedError,
    MissingToolError,
    UnpackTimeoutError,
    UnreadableComic,
)

DJXL = "djxl"
JXLINFO = "jxlinfo"
TIMEOUT = 60.0
# Room for a page at the conversion limit, which takes djxl about half a gigabyte.
MEMORY_BYTES = 2 * 1024**3
MAX_OUTPUT_BYTES = 512 * 1024**2
# A header is a few lines. More than this is a file made to say a lot.
_MAX_HEADER_BYTES = 64 * 1024

# A bare codestream, or one in a container.
_SIGNATURES = (b"\xff\x0a", b"\x00\x00\x00\x0cJXL \r\n\x87\n")
_IMAGE = re.compile(rb"^JPEG XL (image|animation), (\d+)x(\d+),", re.MULTILINE)
_ORIENTATION = re.compile(rb"^Orientation: (\d)", re.MULTILINE)


def is_jxl(data: bytes) -> bool:
    return data.startswith(_SIGNATURES)


@dataclass(frozen=True)
class JxlHeader:
    # As shown, after the orientation, which ``djxl`` applies.
    width: int
    height: int
    animated: bool


class Jxl:
    """Runs the programs. Safe to use from several threads; ``abort`` stops them all for good."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._running: set[subprocess.Popen[bytes]] = set()
        self._aborted = False

    def abort(self) -> None:
        with self._lock:
            self._aborted = True
            for process in self._running:
                process.kill()

    def header(self, data: bytes) -> JxlHeader:
        with tempfile.TemporaryDirectory(prefix="tankobox-jxl-") as directory:
            source = Path(directory, "page.jxl")
            source.write_bytes(data)
            told = Path(directory, "header.txt")
            with told.open("wb") as output:
                self._run([JXLINFO, str(source)], output.fileno())
            with told.open("rb") as file:
                text = file.read(_MAX_HEADER_BYTES)
        # ``jxlinfo`` exits with 0 whatever it was given, so only what it says counts.
        found = _IMAGE.search(text)
        if found is None:
            raise UnreadableComic("it is not a whole JPEG XL image")
        kind, width, height = found[1], int(found[2]), int(found[3])
        turned = _ORIENTATION.search(text)
        if turned is not None and int(turned[1]) >= 5:
            width, height = height, width
        if not width or not height:
            raise UnreadableComic("it is not a whole JPEG XL image")
        return JxlHeader(width, height, kind == b"animation")

    def to_png(self, data: bytes, max_pixels: int) -> bytes:
        """The image as a PNG (an APNG if it moves), unless it holds more than ``max_pixels``."""
        header = self.header(data)
        if header.width * header.height > max_pixels:
            raise UnreadableComic("the image is too large to decode")
        with tempfile.TemporaryDirectory(prefix="tankobox-jxl-") as directory:
            source = Path(directory, "page.jxl")
            source.write_bytes(data)
            made = Path(directory, "page.png")
            self._run([DJXL, "--quiet", "--num_threads", "2", str(source), str(made)], None)
            # Where there is no limit on what is written, it is checked afterwards.
            if not made.is_file() or made.stat().st_size > MAX_OUTPUT_BYTES:
                raise UnreadableComic("the image could not be decoded")
            return made.read_bytes()

    def _check_aborted(self) -> None:
        if self._aborted:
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
            code = process.wait(TIMEOUT)
        except subprocess.TimeoutExpired as error:
            raise UnpackTimeoutError from error
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
            with self._lock:
                self._running.discard(process)
        self._check_aborted()
        if code != 0:
            raise UnreadableComic("the image could not be decoded")
