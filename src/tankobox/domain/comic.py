"""The values that describe libraries and comics."""

from enum import IntEnum, StrEnum, auto


class LibraryType(StrEnum):
    COMICS = auto()
    MANGA = auto()


class LibraryStatus(StrEnum):
    ONLINE = auto()
    OFFLINE = auto()


class FileStatus(StrEnum):
    PRESENT = auto()
    MISSING = auto()
    UNREADABLE = auto()


class ComicFormat(StrEnum):
    CBZ = auto()
    CBR = auto()
    CB7 = auto()
    PDF = auto()
    FOLDER = auto()


class Source(IntEnum):
    """Where a metadata value came from. A higher rank is never replaced by a lower one."""

    FILENAME = 1
    FILE = 2
    PLUGIN = 3
    USER = 4
