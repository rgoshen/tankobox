"""What each inner layer may import.

``domain`` may import only the standard library and itself. ``application`` may also import
``domain`` and the libraries listed here, but no database library, and a converted module may
not import an unconverted one. ``application/ports`` may import only ``domain``, itself and the
standard library.

Only ``import`` statements are read, so ``importlib`` and ``__import__`` would slip past.
"""

import ast
import sys
from pathlib import Path

import pytest

SOURCE = Path(__file__).parents[2] / "src"
DOMAIN = SOURCE / "tankobox" / "domain"
APPLICATION = SOURCE / "tankobox" / "application"

# Libraries that do no input or output.
APPLICATION_LIBRARIES = frozenset({"argon2"})
# The standard library's own databases.
DATABASE_MODULES = frozenset({"dbm", "sqlite3"})

# Modules that don't keep to the rule yet. Each phase of the refactor shortens this, and the
# last one deletes it (docs/superpowers/plans/2026-12-22-application-ports.md).
NOT_CONVERTED = frozenset(
    {
        "tankobox.application.listing",
        "tankobox.application.scanning",
    }
)

# What a converted module may still import from ``infrastructure``: how comics are stored and
# read. Phase 7 moves those interfaces into the ports, and this goes.
_READING = frozenset({"tankobox.infrastructure.archives", "tankobox.infrastructure.safe_path"})
UNTIL_PHASE_7 = {
    "tankobox.application.comic_files": frozenset({"tankobox.infrastructure.storage"}),
    "tankobox.application.cover_job": _READING,
    "tankobox.application.images": _READING,
}


def imported_names(code: str, package: str) -> list[str]:
    """Every module or member that ``code``, a file in ``package``, imports."""
    names: list[str] = []
    for node in ast.walk(ast.parse(code)):
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            module = node.module or ""
            if node.level:
                parents = package.split(".")[: len(package.split(".")) - node.level + 1]
                module = ".".join([*parents, module] if module else parents)
            names += [f"{module}.{alias.name}" for alias in node.names]
    return names


def forbidden(code: str, package: str = "tankobox.domain") -> list[str]:
    return [
        name
        for name in imported_names(code, package)
        if name.split(".")[0] not in sys.stdlib_module_names
        and not name.startswith("tankobox.domain.")
        and name != "tankobox.domain"
    ]


def within(name: str, package: str) -> bool:
    return name == package or name.startswith(f"{package}.")


def forbidden_in_application(code: str, package: str = "tankobox.application") -> list[str]:
    in_ports = within(package, "tankobox.application.ports")
    ours = ("tankobox.domain", "tankobox.application.ports" if in_ports else "tankobox.application")
    libraries = frozenset() if in_ports else APPLICATION_LIBRARIES
    found: list[str] = []
    for name in imported_names(code, package):
        top = name.split(".")[0]
        allowed = (
            (top in sys.stdlib_module_names and top not in DATABASE_MODULES)
            or top in libraries
            or any(within(name, module) for module in ours)
        )
        # An unconverted module would bring in with it what the rule keeps out.
        if not allowed or any(within(name, module) for module in NOT_CONVERTED):
            found.append(name)
    return found


def is_module(name: str) -> bool:
    path = SOURCE.joinpath(*name.split("."))
    return path.is_dir() or path.with_suffix(".py").is_file()


def excused(module: str, names: list[str]) -> list[str]:
    """``names`` without what ``module`` may import until phase 7.

    Only the packages named are excused, with their members, and no module below them.
    """
    allowed = UNTIL_PHASE_7.get(module, frozenset())
    return [
        name
        for name in names
        if name not in allowed and (name.rpartition(".")[0] not in allowed or is_module(name))
    ]


def application_modules() -> dict[str, list[str]]:
    """What each module of ``application`` imports that it may not."""
    modules: dict[str, list[str]] = {}
    for file in sorted(APPLICATION.rglob("*.py")):
        parts = file.relative_to(SOURCE).with_suffix("").parts
        package = ".".join(parts[:-1])
        name = package if parts[-1] == "__init__" else ".".join(parts)
        modules[name] = excused(name, forbidden_in_application(file.read_text(), package))
    return modules


@pytest.mark.parametrize(
    "code",
    [
        "import os.path",
        "from dataclasses import dataclass",
        "from tankobox.domain.comic import Source",
        "from tankobox import domain",
        "from .comic import Source",
        "from . import comic",
    ],
)
def test_allowed_imports_pass(code: str) -> None:
    assert forbidden(code) == []


@pytest.mark.parametrize(
    "code",
    [
        "import sqlalchemy",
        "from pydantic import Field",
        "import tankobox",
        "from tankobox import infrastructure",
        "from tankobox.config import Settings",
        "from .. import config",
        "from ..infrastructure.db import make_engine",
        "def later():\n    import sqlalchemy",
    ],
)
def test_other_imports_are_caught(code: str) -> None:
    assert forbidden(code)


def test_domain_imports_only_the_standard_library_and_itself() -> None:
    files = sorted(DOMAIN.rglob("*.py"))
    assert files, "no domain files found"

    for file in files:
        package = ".".join(file.parent.relative_to(SOURCE).parts)
        assert forbidden(file.read_text(), package) == [], file


@pytest.mark.parametrize(
    "code",
    [
        "import logging",
        "from argon2 import PasswordHasher",
        "from tankobox.domain.comic import Source",
        "from tankobox.application.ports.unit_of_work import UnitOfWork",
        "from .ports import login",
        "from .. import domain",
    ],
)
def test_allowed_application_imports_pass(code: str) -> None:
    assert forbidden_in_application(code) == []


@pytest.mark.parametrize(
    "code",
    [
        "import sqlalchemy",
        "from sqlalchemy.orm import Session",
        "import sqlite3",
        "from PIL import Image",
        "from tankobox.config import Settings",
        "from ..infrastructure.db import make_engine",
        "def later():\n    from tankobox.infrastructure import tables",
    ],
)
def test_other_application_imports_are_caught(code: str) -> None:
    assert forbidden_in_application(code)


def test_application_imports_no_infrastructure_or_database_library() -> None:
    modules = application_modules()
    assert "tankobox.application.auth" in modules, "no application files found"

    broken = {name: found for name, found in modules.items() if found}

    assert {name: found for name, found in broken.items() if name not in NOT_CONVERTED} == {}


def test_every_module_listed_as_not_converted_still_needs_to_be() -> None:
    broken = {name for name, found in application_modules().items() if found}

    assert NOT_CONVERTED - broken == set(), "take these off NOT_CONVERTED"


def test_the_ports_are_never_excused() -> None:
    excuses = NOT_CONVERTED | UNTIL_PHASE_7.keys()

    assert not [name for name in excuses if within(name, "tankobox.application.ports")]


def test_only_what_a_module_is_excused_for_is_let_through() -> None:
    names = [
        "tankobox.infrastructure.storage.storage_for",
        "tankobox.infrastructure.tables.Comic",
        "sqlalchemy.select",
    ]

    assert excused("tankobox.application.comic_files", names) == names[1:]
    assert excused("tankobox.application.auth", names) == names


def test_an_excuse_covers_the_very_package_and_none_below_it() -> None:
    names = [
        "tankobox.infrastructure.archives.open_comic",
        "tankobox.infrastructure.archives",
        "tankobox.infrastructure.archives.zip",
        "tankobox.infrastructure.archives.zip.ZipReader",
    ]

    assert excused("tankobox.application.images", names) == names[2:]


def test_every_excuse_until_phase_7_is_still_needed() -> None:
    for module, allowed in UNTIL_PHASE_7.items():
        file = SOURCE.joinpath(*module.split(".")).with_suffix(".py")
        imported = imported_names(file.read_text(), "tankobox.application")
        for other in allowed:
            assert any(within(name, other) for name in imported), (
                f"{module} no longer needs {other}"
            )


@pytest.mark.parametrize(
    "code",
    [
        "from tankobox.application.listing import find_comics",
        "from tankobox.application import listing",
        "from .listing import find_comics",
        "from . import listing",
        "def later():\n    import tankobox.application.listing",
    ],
)
def test_a_converted_module_may_not_import_an_unconverted_one(code: str) -> None:
    assert forbidden_in_application(code)


@pytest.mark.parametrize(
    "code",
    [
        "from dataclasses import dataclass",
        "from tankobox.domain.comic import Source",
        "from tankobox.application.ports.login import SessionRecord",
        "from .login import SessionRecord",
        "from . import login",
    ],
)
def test_allowed_port_imports_pass(code: str) -> None:
    assert forbidden_in_application(code, "tankobox.application.ports") == []


@pytest.mark.parametrize(
    "code",
    [
        "from tankobox.application.jobs import JobQueue",
        "from ..jobs import JobQueue",
        "from .. import jobs",
        "from tankobox.application.auth import SignedIn",
        "from tankobox.application import image_errors",
        "from argon2 import PasswordHasher",
        "import sqlite3",
    ],
)
def test_other_port_imports_are_caught(code: str) -> None:
    assert forbidden_in_application(code, "tankobox.application.ports")
