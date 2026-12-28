"""One version of Node. Dependabot raises only the Dockerfile's, so these check the other places."""

import json
import re
from pathlib import Path

ROOT = Path(__file__).parents[2]
[NODE] = re.findall(
    r"^FROM .*\bnode:(\d+\.\d+\.\d+)-", (ROOT / "Dockerfile").read_text(), re.MULTILINE
)


def test_ci_uses_the_node_that_builds_the_image() -> None:
    assert (ROOT / "web" / ".node-version").read_text().strip() == NODE


def test_the_web_app_asks_for_the_node_that_builds_the_image() -> None:
    package = json.loads((ROOT / "web" / "package.json").read_text())

    assert package["engines"]["node"] == f"^{NODE}"


def test_the_instructions_name_the_node_that_builds_the_image() -> None:
    contributing = (ROOT / "CONTRIBUTING.md").read_text()

    assert re.findall(r"^- \*\*Node\*\* \(`(.*?)`\)", contributing, re.MULTILINE) == [NODE]
