import logging
from collections.abc import Iterator
from pathlib import Path

import pytest
from sqlalchemy import Engine
from sqlalchemy.orm import Session

from tankobox.domain.comic import LibraryType
from tankobox.infrastructure.db import make_engine, session_factory, upgrade
from tankobox.infrastructure.tables import Library


@pytest.fixture
def engine(tmp_path: Path) -> Iterator[Engine]:
    engine = make_engine(tmp_path / "tankobox.db")
    yield engine
    engine.dispose()


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    upgrade(engine)
    with session_factory(engine)() as session:
        yield session


@pytest.fixture
def library(session: Session) -> Library:
    library = Library(name="Comics", type=LibraryType.COMICS, root_path="/libraries/comics")
    session.add(library)
    session.commit()
    return library


@pytest.fixture(autouse=True)
def restore_logging() -> Iterator[None]:
    """``configure_logging`` changes loggers for the whole process."""
    loggers = [logging.getLogger(name) for name in ("", "uvicorn", "uvicorn.access")]
    loggers.append(logging.getLogger("uvicorn.error"))
    before = [(log, log.level, list(log.handlers), log.propagate) for log in loggers]
    yield
    for log, level, handlers, propagate in before:
        log.setLevel(level)
        log.handlers[:] = handlers
        log.propagate = propagate
