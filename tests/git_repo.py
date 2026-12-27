"""Git in a small repository that a test made, for the tests of the release scripts."""

import subprocess
from pathlib import Path


def git(repo: Path, *arguments: str) -> str:
    identity = ["-c", "user.name=Test", "-c", "user.email=test@example.com"]
    command = ["git", *identity, "-c", "commit.gpgsign=false", *arguments]
    return subprocess.run(command, cwd=repo, check=True, capture_output=True, text=True).stdout


def merge(repo: Path, number: int, title: str, *commits: str, branch: str | None = None) -> None:
    """Merges a pull request as GitHub does, with its title in the merge commit's body."""
    branch = branch or f"feature/{number}"
    git(repo, "switch", "-q", "-c", branch)
    for message in commits or ("wip",):
        git(repo, "commit", "-q", "--allow-empty", "-m", message)
    git(repo, "switch", "-q", "develop")
    message = f"Merge pull request #{number} from rgoshen/{branch}\n\n{title}"
    git(repo, "merge", "-q", "--no-ff", branch, "-m", message)
