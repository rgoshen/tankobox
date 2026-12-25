import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).parents[2]


def test_the_commands_the_app_shows_name_the_container_the_example_makes() -> None:
    compose = (ROOT / "compose.example.yml").read_text(encoding="utf-8")
    strings = (ROOT / "web/src/strings.ts").read_text(encoding="utf-8")

    name = re.search(r"^ {4}container_name: (\S+)$", compose, re.MULTILINE)
    assert name, "compose names the container after its folder, unless told a name"
    assert f"logCommand: 'docker logs {name[1]}'" in strings
    assert f"resetCommand: 'docker exec -it {name[1]} tankobox reset-password'" in strings


def test_it_runs_the_published_image_of_this_version() -> None:
    """A full version, so that a new one, which may upgrade the database, is asked for."""
    compose = (ROOT / "compose.example.yml").read_text(encoding="utf-8")
    version = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]

    images = re.findall(r"^ {4}image: (\S+)$", compose, re.MULTILINE)

    assert images == [f"ghcr.io/rgoshen/tankobox:{version}"]
    assert "build:" not in compose
