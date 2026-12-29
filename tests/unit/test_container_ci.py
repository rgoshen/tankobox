"""Container CI decides from the whole change, including both sides of a rename."""

from pathlib import Path

import pytest

from git_repo import git
from workflows import step


@pytest.mark.parametrize(
    ("path", "skip"),
    [
        ("README.md", True),
        ("docs/user-guide.md", True),
        ("docs/screenshots/grid.png", True),
        ("CONTRIBUTING.md", True),
        ("Dockerfile", False),
        ("uv.lock", False),
        ("web/src/app.ts", False),
        ("unknown.md", False),
        ("docs/script.sh", False),
        ("src/code\nREADME.md", False),
        ("rename", False),
        ("missing-base", False),
        ("empty", False),
    ],
)
def test_container_checks(tmp_path: Path, path: str, skip: bool) -> None:
    repo = tmp_path / "repo"
    git(tmp_path, "init", "-q", "repo")
    (repo / "entrypoint.sh").write_text("original")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "base")
    base = git(repo, "rev-parse", "HEAD").strip()

    if path != "empty":
        (repo / "SUMMARY.md").write_text("change")
    if path == "rename":
        git(repo, "mv", "entrypoint.sh", "README.md")
    elif path == "missing-base":
        base = "0" * 40
    elif path != "empty":
        file = repo / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("change")
    git(repo, "add", ".")
    git(repo, "commit", "--allow-empty", "-qm", "change")

    output = tmp_path / "output"
    output.touch()
    result, _ = step(
        tmp_path,
        "ci.yml",
        "container",
        "Check for documentation only",
        {},
        cwd=repo,
        BASE=base,
        GITHUB_OUTPUT=str(output),
    )
    assert result.returncode == 0, result.stderr
    assert ("docs=true" in output.read_text().splitlines()) is skip
