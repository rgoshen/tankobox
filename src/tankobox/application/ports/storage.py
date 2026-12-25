"""Where a library's files are, and how they are listed and opened.

Paths given to and returned by a ``Storage`` are relative to its root and use ``/``. Nothing
here changes a library, apart from the temporary file that ``probe_write`` creates and removes.
"""

from collections.abc import Callable, Iterator
from contextlib import AbstractContextManager
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol

from tankobox.application.ports.comics import ComicSource
from tankobox.application.ports.folders import LibraryLocation, WriteAccess


class StorageStatus(StrEnum):
    OK = "ok"
    OFFLINE = "offline"
    SIGN_IN_NEEDED = "sign_in_needed"


class StorageUnavailable(OSError):  # noqa: N818 (the name the design uses)
    """The storage, or a folder in it, can't be read. ``reason`` can be shown to the user."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class PathOutsideRoot(ValueError):  # noqa: N818 (the name the design uses)
    """The path is not, or would not stay, inside its root."""


@dataclass(frozen=True)
class DiskFile:
    # NFC, for comparing with what was found before.
    relative_path: str
    # Exactly as the storage names it, for opening.
    disk_path: str
    size: int
    mtime_ns: int


@dataclass(frozen=True)
class Skipped:
    """A file or folder that can't be listed as a ``DiskFile``. Both fields can be shown."""

    path: str
    reason: str


class Storage(Protocol):
    def check(self) -> StorageStatus:
        """Whether the root can be listed. It may be empty."""

    def folders(self, path: str) -> list[str]:
        """The names of the visible folders in ``path``, sorted."""

    def walk(self, skipped: Callable[[Skipped], None] | None = None) -> Iterator[DiskFile]:
        """Every file below the root, apart from hidden, system and linked ones.

        Raises ``StorageUnavailable`` if any folder can't be listed, so that a partial listing is
        never taken for the whole. What can't be listed for its name goes to ``skipped``, or to
        the log without one: a name that isn't UTF-8 (a folder's contents are then left out), or
        a file whose NFC path another file already has.

        Ending normally means the listing is complete: a backend must raise instead if it loses
        the storage, or a folder is replaced, part way.
        """

    def hold_root(self) -> AbstractContextManager[Callable[[], None]]:
        """Holds on to the folder that is the root now, for as long as the block runs.

        What it gives raises ``StorageUnavailable`` once another folder is found at the root,
        such as the one a share was mounted on, however much is in it. Both raise it if the root
        can't be read.
        """

    def source(self, disk_path: str) -> ComicSource:
        """A file, or a folder of images, to open as a comic.

        A storage with no local paths can only give a stream, so it can't give a folder of
        images, or a RAR, without downloading it first.

        Use it straight away. Where it leads is checked when it is made and on each ``open``,
        but readers that open ``local_path`` themselves (RAR, image folders) don't check again.
        Raises ``PathOutsideRoot`` for a path that leads outside the root.
        """

    def probe_write(self) -> WriteAccess:
        """Tests whether files can be created and removed in the root."""


class Storages(Protocol):
    def __call__(self, library: LibraryLocation) -> Storage:
        """The storage holding the library's files."""
