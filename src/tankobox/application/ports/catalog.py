"""What is kept about the comics for browsing and reading them, and the index for searching."""

from collections.abc import Mapping
from typing import Protocol

from tankobox.domain.search import Document


class SearchIndex(Protocol):
    def source(self, comic_id: int) -> tuple[str, Mapping[str, str]] | None:
        """A comic's path and its searched fields, which are what it is indexed from."""

    def write(self, documents: Mapping[int, Document]) -> None:
        """Indexes these comics, leaving alone those whose text has not changed."""


class SearchRepositories(Protocol):
    """What indexing needs of one transaction, which is the one that changes the comic."""

    @property
    def search_index(self) -> SearchIndex: ...
