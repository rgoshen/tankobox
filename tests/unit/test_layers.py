"""The domain layer may import only the standard library and itself."""

import ast
import sys
from pathlib import Path

import pytest

SOURCE = Path(__file__).parents[2] / "src"
DOMAIN = SOURCE / "tankobox" / "domain"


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
