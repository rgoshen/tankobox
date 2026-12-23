from typing import Any

import pytest
from sqlalchemy import Engine, event

from archive_support import require_unar
from memory_uow import MemoryUnitOfWork
from tankobox.infrastructure.db import session_factory, upgrade
from tankobox.infrastructure.unit_of_work import SqliteUnitOfWork


@pytest.fixture
def unar() -> None:
    require_unar()


@pytest.fixture(params=["sqlite", "memory"])
def uow(request: pytest.FixtureRequest) -> SqliteUnitOfWork | MemoryUnitOfWork:
    """Each unit of work in turn, for the contract tests."""
    if request.param == "memory":
        return MemoryUnitOfWork()
    engine: Engine = request.getfixturevalue("engine")
    upgrade(engine)

    def impatient(connection: Any, record: Any) -> None:
        connection.execute("PRAGMA busy_timeout=20")

    event.listen(engine, "connect", impatient)
    engine.dispose()
    return SqliteUnitOfWork(session_factory(engine))
