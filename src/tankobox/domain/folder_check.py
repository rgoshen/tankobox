"""The quick check's rules: what a new folder's listing says of the comics on record.
Plain rules, with no disk or database."""

import hashlib
import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from tankobox.domain.comic import FileStatus
from tankobox.domain.scan_plan import FoundFile, KnownComic
from tankobox.domain.search import real_path


@dataclass(frozen=True)
class Comparison[F: FoundFile]:
    """How a library's comics meet the files of a new folder."""

    # Comics the folder holds: those not missing, and those marked missing whose
    # file is here, which the scan gives back with their progress.
    total: int
    # Of the not-missing ones, those the listing could not find, by id, sorted.
    missing: list[int]
    # Files that answer no comic on record.
    unmatched: list[F]


def compare_folder[F: FoundFile](known: Sequence[KnownComic], found: Sequence[F]) -> Comparison[F]:
    """A comic is found if a file at its path has its size; the modified time is not
    compared, as copying to another drive often changes it. A path parked by a move
    is compared by the path its file would have, so the folder that holds a comic's
    own file finds it. A comic already missing is not in the missing list, but a file
    at its path is not a new one either: the scan gives the comic back, and the
    folder holds it, so it counts in the total and the found.
    """
    alive = [comic for comic in known if comic.status is not FileStatus.MISSING]
    gone = [comic for comic in known if comic.status is FileStatus.MISSING]
    found_keys = {(file.relative_path, file.size) for file in found}
    alive_keys = {(real_path(comic.relative_path), comic.size) for comic in alive}
    gone_keys = {(real_path(comic.relative_path), comic.size) for comic in gone}
    missing = sorted(
        comic.id
        for comic in alive
        if (real_path(comic.relative_path), comic.size) not in found_keys
    )
    # A file that answers both is the alive comic's: a new record at a missing
    # comic's own path is not the missing comic coming back.
    returned = [
        file
        for file in found
        if (file.relative_path, file.size) in gone_keys
        and (file.relative_path, file.size) not in alive_keys
    ]
    known_keys = alive_keys | gone_keys
    unmatched = [file for file in found if (file.relative_path, file.size) not in known_keys]
    return Comparison(len(alive) + len(returned), missing, unmatched)


def digest(known: Iterable[KnownComic]) -> str:
    """A stamp of the comics on record, by id: the switch refuses a check whose library
    has changed since it was made."""
    rows = sorted(
        (comic.id, comic.relative_path, comic.size, comic.status.value) for comic in known
    )
    return hashlib.sha256(json.dumps(rows).encode()).hexdigest()
