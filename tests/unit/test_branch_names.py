"""The check that CI makes of a pull request's branch: see CONTRIBUTING.md, "How to work"."""

import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[2] / ".github" / "scripts" / "check-branch-name.sh"


def check(head: str, base: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["bash", SCRIPT, head, base], capture_output=True, text=True, check=False)


@pytest.mark.parametrize(
    ("head", "base"),
    [
        ("feature/branch-names", "develop"),
        ("docs/readme", "develop"),
        ("chore/clean-up", "develop"),
        ("bugfix/issue-76", "develop"),
        ("bugfix/merge-0.1.0", "develop"),
        ("release/0.2.0", "develop"),
        ("hotfix/0.1.1", "develop"),
        ("feature/second", "feature/first"),
        ("release/0.2.0", "main"),
        ("hotfix/0.1.1", "main"),
        ("dependabot/uv/develop/python-1a2b3c4d5e", "develop"),
        ("dependabot/npm_and_yarn/web/develop/types/node-26.0.0", "develop"),
        ("dependabot/github_actions/develop/actions/checkout-8.0.0", "develop"),
    ],
)
def test_a_branch_named_by_the_rules_passes(head: str, base: str) -> None:
    result = check(head, base)

    assert result.returncode == 0, result.stdout


@pytest.mark.parametrize(
    ("head", "base"),
    [
        ("my-change", "develop"),
        ("docs/", "develop"),
        ("chore/Two", "develop"),
        ("chores/cleanup", "develop"),
        ("docs/readme", "main"),
        ("chore/clean-up", "main"),
        ("spike/cloud", "develop"),
        ("feature/", "develop"),
        ("feature/Two Words", "develop"),
        ("feature/CamelCase", "develop"),
        ("feature/a/b", "develop"),
        ("feature/a\nfeature/b", "develop"),
        ("xfeature/a", "develop"),
        ("main", "develop"),
        ("release/next", "develop"),
        ("release/01.2.0", "main"),
        ("release/v0.2.0", "main"),
        ("release/0.2.0-rc1", "main"),
        ("feature/branch-names", "main"),
        ("bugfix/merge-0.1.0", "main"),
        ("develop", "main"),
        ("", "develop"),
        ("dependabot/uv/develop/python-1a2b3c4d5e", "main"),
        ("dependabot/", "develop"),
        ("dependabot/uv\nfeature/b", "develop"),
    ],
)
def test_any_other_branch_is_refused_and_told_what_to_use(head: str, base: str) -> None:
    result = check(head, base)

    assert result.returncode == 1
    assert "::error::" in result.stdout
    assert "release/" in result.stdout


def test_a_name_cannot_give_github_a_command_of_its_own() -> None:
    result = check("bad\n::add-mask::x", "develop")

    assert result.returncode == 1
    assert not any(line.startswith("::add-mask") for line in result.stdout.splitlines())
