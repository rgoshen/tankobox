"""The libraries folder, and what is asked of the folders in it.

Paths are relative to the libraries folder, with ``/`` separators; the whole folder is ``""``.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class WriteAccess:
    writable: bool
    reason: str | None = None


@dataclass(frozen=True)
class LibraryLocation:
    """Where a library's files are: which kind of storage, and the folder in it."""

    location: str
    root_path: str


class OutsideLibraries(Exception):  # noqa: N818
    """The path is not, or would not stay, inside the libraries folder."""


class FolderUnreadable(Exception):  # noqa: N818
    """A folder can't be listed. ``reason`` can be shown to the user."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


class LibraryFolders(Protocol):
    def is_mounted(self) -> bool:
        """Whether the libraries folder is there."""

    def resolve(self, path: str) -> str:
        """Where ``path`` really leads, as a path in the libraries folder. It need not exist.

        Raises ``OutsideLibraries``.
        """

    def overlapping(self, path: str, others: Sequence[str]) -> int | None:
        """The index of the first of ``others`` that is the folder ``path``, holds it or is
        in it. None if none is. Raises ``OutsideLibraries`` for ``path``.
        """

    def subfolders(self, path: str) -> list[str]:
        """The names of the visible folders in ``path``, sorted.

        Raises ``OutsideLibraries`` or ``FolderUnreadable``.
        """

    def holds_anything(self, path: str) -> bool:
        """Whether ``path`` holds a file or a folder that a scan would look at: hidden and
        system names, and links, do not count.

        Raises ``OutsideLibraries`` or ``FolderUnreadable``.
        """

    def probe_write(self, path: str) -> WriteAccess:
        """Tests whether files can be created and removed in the folder ``path``."""

    def recheck_write(self, library: LibraryLocation) -> WriteAccess | None:
        """``probe_write`` for a library that exists. None if its folder is away."""
