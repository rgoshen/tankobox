"""What each inner layer may import.

``domain`` may import only the standard library and itself. ``application`` may also import
``domain`` and the libraries listed here, so not ``infrastructure``, a database library, Pillow
or a library that reads archives. ``application/ports`` may import only ``domain``, itself and the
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
        if not allowed:
            found.append(name)
    return found


def application_modules() -> dict[str, list[str]]:
    """What each module of ``application`` imports that it may not."""
    modules: dict[str, list[str]] = {}
    for file in sorted(APPLICATION.rglob("*.py")):
        parts = file.relative_to(SOURCE).with_suffix("").parts
        package = ".".join(parts[:-1])
        name = package if parts[-1] == "__init__" else ".".join(parts)
        modules[name] = forbidden_in_application(file.read_text(), package)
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
        "import rarfile",
        "import py7zr",
        "import pypdfium2",
        "from tankobox.infrastructure.storage import storage_for",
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

    assert {name: found for name, found in modules.items() if found} == {}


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
