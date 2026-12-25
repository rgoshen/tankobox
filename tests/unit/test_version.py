"""One version, in pyproject.toml. These check every other place that has to agree with it."""

import json
import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).parents[2]
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]


def test_the_version_is_major_minor_and_patch() -> None:
    assert re.fullmatch(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)", VERSION)


def test_the_lock_file_has_the_same_version() -> None:
    lock = tomllib.loads((ROOT / "uv.lock").read_text())

    assert [p["version"] for p in lock["package"] if p["name"] == "tankobox"] == [VERSION]


def test_an_image_built_without_a_version_is_labelled_with_it() -> None:
    """As ``docker compose up --build``, which passes no arguments, builds it."""
    dockerfile = (ROOT / "Dockerfile").read_text()

    assert re.findall(r"^ARG VERSION=(.*)$", dockerfile, re.MULTILINE) == [VERSION]


def test_the_web_app_has_no_version_of_its_own() -> None:
    assert "version" not in json.loads((ROOT / "web" / "package.json").read_text())


def test_the_changelog_has_this_version_and_room_for_what_comes_next() -> None:
    changelog = (ROOT / "CHANGELOG.md").read_text()

    sections = re.findall(r"^## \[(.+?)\]", changelog, re.MULTILINE)

    assert VERSION in sections
    assert "Unreleased" in sections[: sections.index(VERSION)]
