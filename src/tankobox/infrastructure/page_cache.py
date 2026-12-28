"""Unpacked and resized pages on disk, limited in size.

Each comic has a folder, named by its key, and is used and removed as one. The files are the
index: it is rebuilt from them at start, with a folder's modified time as when it was last used.
Files may vanish underneath it, and a disk that fails only means that nothing is kept.

A cache folder that is a link, or is in one, is not used: keeping within its limit means removing
folders, which would be those at the other end.
"""

import logging
import os
import shutil
import tempfile
import threading
import time
from collections import Counter, OrderedDict
from collections.abc import Iterator
from contextlib import contextmanager, suppress
from pathlib import Path

from tankobox.application.ports.images import Put
from tankobox.infrastructure.config_access import closed_folder, not_writable

log = logging.getLogger(__name__)

_PART = ".tmp"
# How long after a failed write the disk is taken to be still failing.
_FAILING_SECONDS = 60.0


class PageCache:
    """Safe to use from several threads, but only one process may have ``root``."""

    def __init__(self, root: Path, max_bytes: int) -> None:
        self.root = root
        self.max_bytes = max_bytes
        self._lock = threading.Lock()
        self._pins: Counter[str] = Counter()
        # The size of each file by comic, the least recently used comic first.
        self._comics: OrderedDict[str, dict[str, int]] = OrderedDict()
        self._total = 0
        self._failed_until = 0.0
        self._linked = False
        for folder in (root.parent, root):
            if folder.is_symlink():
                self._linked = True
                log.warning(
                    "%s is a link, so no pages are cached and nothing there is touched. To keep"
                    " the page cache in another folder, mount that folder at %s instead.",
                    folder,
                    root.parent,
                )
                break
        if not self._linked:
            self._load()

    @property
    def failing(self) -> bool:
        """Whether a write failed lately and none has worked since."""
        return time.monotonic() < self._failed_until

    def _load(self) -> None:
        """Takes in what is on disk, removes what a stopped process left half written, and
        names in one line of the log the folders that can't be written to.
        """
        closed = {top} if (top := closed_folder(self.root)) else set()
        found: list[tuple[int, str, dict[str, int]]] = []
        try:
            folders = [
                folder
                for folder in self.root.iterdir()
                if folder.is_dir() and not folder.is_symlink()
            ]
        except FileNotFoundError:
            folders = []
        except PermissionError:
            # The folder above, if that is what keeps us out, and not both.
            closed.add(top or self.root)
            folders = []
        except OSError:
            log.warning("the page cache cannot be read", exc_info=True)
            folders = []
        for folder in folders:
            # One that can only be read still has pages to give.
            if closed_folder(folder) == folder:
                closed.add(folder)
            files = {}
            try:
                for file in folder.iterdir():
                    if file.is_symlink():
                        continue
                    if file.suffix == _PART:
                        file.unlink(missing_ok=True)
                    else:
                        files[file.name] = file.stat().st_size
                found.append((folder.stat().st_mtime_ns, folder.name, files))
            except PermissionError:
                closed.add(folder)
            except OSError:
                log.warning("part of the page cache cannot be read", exc_info=True)
        if closed:
            log.warning(not_writable("pages", closed))
        for _, key, files in sorted(found):
            self._comics[key] = files
            self._total += sum(files.values())
        # The limit may be lower than it was.
        self._make_room(0, keep=None)

    def _used(self, key: str) -> None:
        self._comics.move_to_end(key)
        with suppress(OSError):
            os.utime(self.root / key)

    def _forget(self, key: str, name: str) -> None:
        self._total -= self._comics.get(key, {}).pop(name, 0)

    def _remove(self, key: str) -> None:
        self._total -= sum(self._comics.pop(key, {}).values())
        shutil.rmtree(self.root / key, ignore_errors=True)

    def _make_room(self, size: int, keep: str | None) -> bool:
        """Removes comics not in use, oldest first, until ``size`` more bytes fit."""
        for key in list(self._comics):
            if self._total + size <= self.max_bytes:
                return True
            if key != keep and not self._pins[key]:
                self._remove(key)
        return self._total + size <= self.max_bytes

    @contextmanager
    def pinned(self, key: str) -> Iterator[None]:
        """Keeps the comic from being removed while it is being worked on."""
        with self._lock:
            self._pins[key] += 1
        try:
            yield
        finally:
            with self._lock:
                self._pins[key] -= 1
                if not self._pins[key]:
                    del self._pins[key]

    def has(self, key: str, name: str) -> bool:
        """Whether the file is there and may be read. One that may not, copied in by another
        user, say, is made again and replaced.
        """
        path = self.root / key / name
        return not self._linked and path.is_file() and os.access(path, os.R_OK)

    def get(self, key: str, name: str) -> bytes | None:
        if self._linked:
            return None
        with self.pinned(key):
            try:
                data = (self.root / key / name).read_bytes()
            except OSError:
                with self._lock:
                    # It may have been written since.
                    if not self.has(key, name):
                        self._forget(key, name)
                return None
            with self._lock:
                if key in self._comics:
                    self._used(key)
            return data

    def put(self, key: str, name: str, data: bytes) -> Put:
        """Stores the file in one step, or leaves nothing and says why."""
        # As a comic too large for the cache, which is then read a page at a time.
        if self._linked or len(data) > self.max_bytes:
            return Put.NO_ROOM
        with self.pinned(key):
            folder = self.root / key
            part = None
            try:
                folder.mkdir(parents=True, exist_ok=True)
                descriptor, temporary = tempfile.mkstemp(dir=folder, suffix=_PART)
                part = Path(temporary)
                with os.fdopen(descriptor, "wb") as file:
                    file.write(data)
                # Under the lock together, so that what is counted is what is there.
                with self._lock:
                    before = self._comics.get(key, {}).get(name, 0)
                    if not self._make_room(len(data) - before, keep=key):
                        return Put.NO_ROOM
                    part.replace(folder / name)
                    self._forget(key, name)
                    self._comics.setdefault(key, {})[name] = len(data)
                    self._total += len(data)
                    self._used(key)
                    self._failed_until = 0.0
            except OSError:
                log.warning("a page could not be cached", exc_info=True)
                self._failed_until = time.monotonic() + _FAILING_SECONDS
                return Put.FAILED
            finally:
                if part is not None:
                    part.unlink(missing_ok=True)
            return Put.STORED

    def discard(self, key: str) -> None:
        """Removes a comic's files, whether or not it is in use."""
        if self._linked:
            return
        with self._lock:
            self._remove(key)
