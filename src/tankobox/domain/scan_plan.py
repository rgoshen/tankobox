"""What a scan should change. Plain rules, with no disk or database."""

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

from tankobox.domain.comic import FileStatus

# Fewer than this many vanishing at once never needs the user's word.
CONFIRM_AT_LEAST = 10
# Nor does this share of a library or less, in percent.
CONFIRM_ABOVE_PERCENT = 20


class FoundFile(Protocol):
    """A comic as the storage lists it."""

    @property
    def relative_path(self) -> str: ...
    @property
    def size(self) -> int: ...
    @property
    def mtime_ns(self) -> int: ...


@dataclass(frozen=True)
class KnownComic:
    """A comic as the database has it."""

    id: int
    relative_path: str
    disk_path: str
    size: int
    mtime_ns: int
    status: FileStatus


@dataclass(frozen=True)
class ScanPlan[F: FoundFile]:
    offline: bool
    to_read: list[F]
    # Comics that were there before and whose path now is not.
    vanished: list[int]


def plan_scan[F: FoundFile](
    known: Sequence[KnownComic], found: Sequence[F], root_ok: bool
) -> ScanPlan[F]:
    """``found`` is every comic in the library, and ``root_ok`` whether it could be listed.

    A library that can't be listed, or lists nothing where there were comics, is offline and
    nothing is to change. Unreadable and missing comics that are found are read again even if
    their file looks the same.
    """
    there = [comic for comic in known if comic.status is not FileStatus.MISSING]
    if not root_ok or (there and not found):
        return ScanPlan(True, [], [])
    by_path = {comic.relative_path: comic for comic in known}
    to_read = [
        file
        for file in found
        if (comic := by_path.get(file.relative_path)) is None
        or comic.status is not FileStatus.PRESENT
        or (comic.size, comic.mtime_ns) != (file.size, file.mtime_ns)
    ]
    listed = {file.relative_path for file in found}
    return ScanPlan(False, to_read, [c.id for c in there if c.relative_path not in listed])


def match_moves(new: dict[str, str], missing: dict[int, str]) -> dict[str, int]:
    """Which comic is now at which path, going by fingerprint.

    ``new`` maps a path to what is at it, and ``missing`` a comic to what it was. They are
    matched only where exactly one path and exactly one comic share a fingerprint.
    """
    paths = Counter(new.values())
    comics = Counter(missing.values())
    found = {fingerprint: comic for comic, fingerprint in missing.items()}
    return {
        path: found[fingerprint]
        for path, fingerprint in new.items()
        if paths[fingerprint] == 1 and comics[fingerprint] == 1
    }


def needs_confirmation(total: int, missing: int) -> bool:
    """Whether so many of ``total`` comics vanishing looks more like a fault than a decision."""
    return missing >= CONFIRM_AT_LEAST and missing * 100 > total * CONFIRM_ABOVE_PERCENT


def may_be_marked(total: int, gone: set[int], waiting: set[int], approved: set[int]) -> set[int]:
    """Which of the ``gone`` comics may be marked missing now, out of ``total``.

    ``waiting`` are those the user was last asked about, and ``approved`` those of them the
    user has confirmed. Confirmed ones are marked. The others are marked together if they
    would not need confirming by themselves, and otherwise all wait. While some are still
    unconfirmed the share of the library is not looked at again, as comics added since would
    make it smaller.
    """
    confirmed = gone & approved
    others = gone - approved
    still_asked = bool(waiting - approved) and len(others) >= CONFIRM_AT_LEAST
    if still_asked or needs_confirmation(total - len(confirmed), len(others)):
        return confirmed
    return gone
