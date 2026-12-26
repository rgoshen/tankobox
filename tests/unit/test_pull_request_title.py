"""The check that CI makes of a pull request's title, which becomes a line of the changelog."""

import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[2] / ".github" / "scripts" / "check-title.sh"


def check(title: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["bash", SCRIPT, title], capture_output=True, text=True, check=False)


@pytest.mark.parametrize(
    "title",
    [
        "feat: show more",
        "fix(web): keep the order of a list",
        "feat!: move the settings",
        "fix(reader)!: forget old places",
        "chore: release 0.2.0",
        "refactor!: move the settings",
        "feat: read `<Series>` and `@name`",
        "ci: refuse pull requests from branches with the wrong name",
    ],
)
def test_a_conventional_title_passes(title: str) -> None:
    result = check(title)

    assert result.returncode == 0, result.stdout


@pytest.mark.parametrize(
    "title",
    [
        "Show more",
        "feature: show more",
        "feat show more",
        "feat:show more",
        "feat: ",
        "feat:  two spaces",
        "Feat: show more",
        "feat: show more.",
        "feat(): show more",
        "feat: a\nfix: b",
        "feat: read <Series>",
        "fix: thank @someone",
        'Revert "feat: show more"',
        "",
    ],
)
def test_any_other_title_is_refused_and_told_what_to_use(title: str) -> None:
    result = check(title)

    assert result.returncode == 1
    assert "::error::" in result.stdout
    assert "feat: " in result.stdout


def test_a_title_cannot_give_github_a_command_of_its_own() -> None:
    result = check("bad\n::add-mask::x")

    assert result.returncode == 1
    assert not any(line.startswith("::add-mask") for line in result.stdout.splitlines())
