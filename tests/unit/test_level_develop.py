"""What a release does to develop once it is published: see CONTRIBUTING.md, "Make a release"."""

import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[2] / ".github" / "scripts" / "level-develop.sh"

# Nothing of the developer's own Git settings, such as signing.
ENVIRONMENT = {
    **{name: value for name, value in os.environ.items() if not name.startswith("GIT_")},
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
    "GIT_AUTHOR_NAME": "Test",
    "GIT_AUTHOR_EMAIL": "test@example.com",
    "GIT_COMMITTER_NAME": "Test",
    "GIT_COMMITTER_EMAIL": "test@example.com",
}


def git(folder: Path, *command: str) -> str:
    return subprocess.run(
        ["git", *command], cwd=folder, env=ENVIRONMENT, check=True, capture_output=True, text=True
    ).stdout.strip()


def level(folder: Path, commit: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", SCRIPT, commit],
        cwd=folder,
        env=ENVIRONMENT,
        capture_output=True,
        text=True,
        check=False,
    )


def commit(folder: Path, message: str) -> str:
    git(folder, "commit", "--quiet", "--allow-empty", "--message", message)
    git(folder, "push", "--quiet", "origin", "HEAD")
    return git(folder, "rev-parse", "HEAD")


@pytest.fixture
def origin(tmp_path: Path) -> Path:
    folder = tmp_path / "origin.git"
    git(tmp_path, "init", "--quiet", "--bare", "--initial-branch=main", str(folder))
    return folder


@pytest.fixture
def work(tmp_path: Path, origin: Path) -> Path:
    """A copy in which release 0.2.0, made from develop, was merged into main."""
    folder = tmp_path / "work"
    git(tmp_path, "clone", "--quiet", str(origin), str(folder))
    commit(folder, "chore: start")
    git(folder, "switch", "--quiet", "--create", "develop")
    commit(folder, "feat: something new")
    git(folder, "switch", "--quiet", "--create", "release/0.2.0")
    commit(folder, "chore: release 0.2.0")
    git(folder, "switch", "--quiet", "main")
    git(folder, "merge", "--quiet", "--no-ff", "--message", "Merge release", "release/0.2.0")
    git(folder, "push", "--quiet", "origin", "main")
    return folder


def test_develop_moves_to_the_release_when_it_has_nothing_newer(origin: Path, work: Path) -> None:
    released = git(work, "rev-parse", "main")

    result = level(work, released)

    assert result.returncode == 0, result.stderr
    assert git(origin, "rev-parse", "develop") == released


def test_newer_work_on_develop_is_left_for_a_pull_request(origin: Path, work: Path) -> None:
    released = git(work, "rev-parse", "main")
    git(work, "switch", "--quiet", "develop")
    newer = commit(work, "feat: for the release after")

    result = level(work, released)

    assert result.returncode == 1
    assert git(origin, "rev-parse", "develop") == newer


def test_work_merged_since_the_copy_was_made_is_noticed(
    tmp_path: Path, origin: Path, work: Path
) -> None:
    released = git(work, "rev-parse", "main")
    other = tmp_path / "other"
    git(tmp_path, "clone", "--quiet", "--branch", "develop", str(origin), str(other))
    newer = commit(other, "feat: merged by someone else")

    result = level(work, released)

    assert result.returncode == 1
    assert git(origin, "rev-parse", "develop") == newer


def test_running_it_again_changes_nothing(origin: Path, work: Path) -> None:
    released = git(work, "rev-parse", "main")
    level(work, released)
    git(work, "switch", "--quiet", "develop")
    git(work, "pull", "--quiet", "--ff-only", "origin", "develop")
    newer = commit(work, "feat: for the release after")

    result = level(work, released)

    assert result.returncode == 0, result.stderr
    assert git(origin, "rev-parse", "develop") == newer


def test_a_refused_push_is_left_for_a_pull_request_and_says_so(origin: Path, work: Path) -> None:
    before = git(origin, "rev-parse", "develop")
    hook = origin / "hooks" / "pre-receive"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)

    result = level(work, git(work, "rev-parse", "main"))

    assert result.returncode == 1
    assert "::warning::" in result.stdout
    assert git(origin, "rev-parse", "develop") == before
