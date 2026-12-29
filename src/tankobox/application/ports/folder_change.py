"""What a folder change keeps: the newest check of each library's new folder, until the
switch spends it or a newer check replaces it."""

from dataclasses import dataclass
from typing import Protocol

from tankobox.application.ports.folders import WriteAccess
from tankobox.application.ports.libraries import LibraryRepositories
from tankobox.application.ports.scanning import ScanRepositories


@dataclass(frozen=True)
class NewCheck:
    library_id: int
    root_path: str
    # Comics that are not missing.
    total: int
    # Those the quick check could not find, by id, sorted.
    missing_ids: list[int]
    # Files that are no known comic.
    new_files: int
    # A stamp of the comics on record, so the switch can refuse a stale check.
    digest: str


@dataclass(frozen=True)
class StoredCheck(NewCheck):
    id: int
    # Whether the deeper check has recorded its numbers.
    looked: bool
    # The job doing that deeper check, if one is or was. Old jobs are pruned, so this
    # names no foreign key.
    job_id: int | None


class FolderChangeRepository(Protocol):
    def find(self, library_id: int) -> StoredCheck | None: ...

    def replace(self, check: NewCheck) -> StoredCheck:
        """Keeps this as the library's newest check, with an id no check has had before."""

    def start_looking(self, check_id: int, job_id: int) -> None:
        """Names the job looking inside this check."""

    def record_looked(self, check_id: int, result: NewCheck) -> bool:
        """Keeps the deeper check's numbers and says the check has been looked at.
        False if the check was replaced, which writes nothing."""

    def move(
        self, library_id: int, root_path: str, access: WriteAccess, confirmed: list[int]
    ) -> None:
        """Switches the library to its new folder, marks it as just moved, takes the
        confirmed comics as waiting and approved, and spends the check."""


class FolderChangeRepositories(ScanRepositories, LibraryRepositories, Protocol):
    """What a folder change needs of one transaction."""

    @property
    def folder_changes(self) -> FolderChangeRepository: ...
