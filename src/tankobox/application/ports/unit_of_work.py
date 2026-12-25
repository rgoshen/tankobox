"""One transaction, and the repositories that work inside it.

Each use case names the repositories it needs as a protocol of its own, such as
``LoginRepositories``, and asks for a ``UnitOfWork`` of that.
"""

from contextlib import AbstractContextManager
from typing import Protocol


class DatabaseUnavailable(Exception):  # noqa: N818  (not every case is a fault)
    """The database could not do this now. The original error is the cause."""


class DatabaseBusy(DatabaseUnavailable):
    """Another connection holds the database. Trying again later may work."""


class DatabaseFull(DatabaseUnavailable):
    """The database cannot grow: there is no more room for it."""


class UnitOfWork[R](Protocol):
    """Each call is a transaction of its own. Either can raise ``DatabaseUnavailable``.

    ``R`` is the repositories of one transaction. Use them only until it ends.
    """

    def read(self) -> AbstractContextManager[R]:
        """For looking only: nothing written in it is kept.

        It is not a snapshot: each query may see what has been committed since the last.
        """

    def write(self) -> AbstractContextManager[R]:
        """Holds the write lock from the start, so what it reads can't change before it writes.

        It commits at the end, and keeps nothing if an exception leaves the block.
        """
