"""Container CI decides from the whole change, including both sides of a rename."""

from pathlib import Path

import pytest

from git_repo import git
from workflows import jobs, step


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
        ("linked-readme", False),
        ("deleted-readme", False),
        ("missing-base", False),
        ("empty", False),
    ],
)
def test_container_checks(tmp_path: Path, path: str, skip: bool) -> None:
    check_change(tmp_path, path, "develop", skip)


@pytest.mark.parametrize("target", ["feature/first", "main", ""], ids=["stacked", "main", "push"])
def test_only_pull_requests_into_develop_can_skip(tmp_path: Path, target: str) -> None:
    check_change(tmp_path, "README.md", target, False)


@pytest.mark.parametrize("head", ["release/0.2.0", "hotfix/0.1.2"])
def test_branches_that_can_retarget_main_always_run(tmp_path: Path, head: str) -> None:
    check_change(tmp_path, "README.md", "develop", False, head)


def check_change(
    tmp_path: Path, path: str, target: str, skip: bool, head: str = "docs/readme"
) -> None:
    repo = tmp_path / "repo"
    git(tmp_path, "init", "-q", "repo")
    readme = repo / "README.md"
    readme.write_text("introduction")
    (repo / "entrypoint.sh").write_text("original")
    git(repo, "add", ".")
    git(repo, "commit", "-qm", "base")
    base = git(repo, "rev-parse", "HEAD").strip()

    if path != "empty":
        (repo / "SUMMARY.md").write_text("change")
    if path == "rename":
        git(repo, "mv", "-f", "entrypoint.sh", "README.md")
    elif path == "linked-readme":
        (repo / "docs").mkdir()
        readme.rename(repo / "docs/readme.md")
        readme.symlink_to("docs/readme.md")
    elif path == "deleted-readme":
        readme.unlink()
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
        TARGET=target,
        SOURCE=head,
        GITHUB_OUTPUT=str(output),
    )
    assert result.returncode == 0, result.stderr
    assert ("docs=true" in output.read_text().splitlines()) is skip


def test_all_container_steps_after_the_decision_respect_it() -> None:
    job = jobs("ci.yml")["container"]
    decision, *later = job.split("      - name: Check for documentation only", 1)[1].split(
        "\n      - "
    )
    assert "id: changes" in decision
    assert later
    for block in later:
        if "uses: actions/upload-artifact@" in block and block.startswith("if: failure()"):
            continue
        assert "if: steps.changes.outputs.docs != 'true'" in block, block
