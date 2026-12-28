"""The quick check's rules: what a new folder's listing says of the comics on record.
Plain rules, with no disk or database."""

import hashlib
import json
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from tankobox.domain.comic import FileStatus
from tankobox.domain.scan_plan import FoundFile, KnownComic


@dataclass(frozen=True)
class Comparison[F: FoundFile]:
    """How a library's comics meet the files of a new folder."""

    # Comics that are not missing.
    total: int
    # Those of them the listing could not find, by id, sorted.
    missing: list[int]
    # Files that are no known comic.
    unmatched: list[F]


def compare_folder[F: FoundFile](known: Sequence[KnownComic], found: Sequence[F]) -> Comparison[F]:
    """A comic is found if a file at its path has its size; the modified time is not
    compared, as copying to another drive often changes it. A comic already missing is
    nobody's business here: it counts in neither total nor missing, and a file at its
    path is a new one.
    """
    alive = [comic for comic in known if comic.status is not FileStatus.MISSING]
    found_keys = {(file.relative_path, file.size) for file in found}
    missing = sorted(
        comic.id for comic in alive if (comic.relative_path, comic.size) not in found_keys
    )
    known_keys = {(comic.relative_path, comic.size) for comic in alive}
    unmatched = [file for file in found if (file.relative_path, file.size) not in known_keys]
    return Comparison(len(alive), missing, unmatched)


def digest(known: Iterable[KnownComic]) -> str:
    """A stamp of the comics on record, by id: the switch refuses a check whose library
    has changed since it was made."""
    rows = sorted(
        (comic.id, comic.relative_path, comic.size, comic.status.value) for comic in known
    )
    return hashlib.sha256(json.dumps(rows).encode()).hexdigest()
