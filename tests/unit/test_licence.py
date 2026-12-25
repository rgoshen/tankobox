"""The licence is stated in several places. These keep them saying the same."""

import tomllib
from pathlib import Path

ROOT = Path(__file__).parents[2]
LICENCE = "AGPL-3.0-only"


def test_the_licence_file_is_the_one_the_package_names() -> None:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]

    assert project["license"] == LICENCE
    assert project["license-files"] == ["LICENSE"]
    text = (ROOT / "LICENSE").read_text()
    assert text.split()[:9] == [
        "GNU",
        "AFFERO",
        "GENERAL",
        "PUBLIC",
        "LICENSE",
        "Version",
        "3,",
        "19",
        "November",
    ]


def test_the_image_is_labelled_with_the_licence_and_carries_it() -> None:
    dockerfile = (ROOT / "Dockerfile").read_text()

    assert f'org.opencontainers.image.licenses="{LICENCE}"' in dockerfile
    assert "COPY README.md LICENSE ./" in dockerfile
    assert "!LICENSE" in (ROOT / ".dockerignore").read_text().splitlines()
