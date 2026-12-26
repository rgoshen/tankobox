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
    """As a plain ``docker build``, which passes no arguments, builds it."""
    dockerfile = (ROOT / "Dockerfile").read_text()

    assert re.findall(r"^ARG VERSION=(.*)$", dockerfile, re.MULTILINE) == [VERSION]


def test_the_web_app_has_no_version_of_its_own() -> None:
    assert "version" not in json.loads((ROOT / "web" / "package.json").read_text())


def test_the_newest_part_of_the_changelog_is_this_version_and_says_something() -> None:
    changelog = (ROOT / "CHANGELOG.md").read_text()

    newest = re.split(r"^## ", changelog, flags=re.MULTILINE)[1]

    assert re.match(rf"\[{re.escape(VERSION)}\] - \d{{4}}-\d\d-\d\d\n", newest)
    assert "\n- " in newest
