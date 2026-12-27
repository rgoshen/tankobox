"""What develop needs, decided once a day, on a small repository of its own."""

import os
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from unittest import mock

import pytest

from git_repo import git, merge

SCRIPT = Path(__file__).parents[2] / ".github" / "scripts" / "decide_release.py"

UPDATE = "fix(deps): update `fastapi` to 1.0.0"
TOOL = "build(deps): update `ruff` to 1.0.0"
OWN = "feat: show more"

# Who Git says wrote and committed a commit of Dependabot's, and who else might have.
DEPENDABOT = {"GIT_AUTHOR_NAME": "dependabot[bot]", "GIT_COMMITTER_EMAIL": "noreply@github.com"}
ADDED = {"GIT_AUTHOR_NAME": "Someone", "GIT_COMMITTER_EMAIL": "someone@example.com"}
AMENDED = {"GIT_COMMITTER_EMAIL": "someone@example.com"}
EDITED_ON_GITHUB = {"GIT_AUTHOR_NAME": "Someone"}


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    """develop and origin/main, both at release 0.1.0."""
    git(tmp_path, "init", "-q", "-b", "develop")
    set_version(tmp_path, "0.1.0")
    git(tmp_path, "tag", "v0.1.0")
    bring_to_main(tmp_path)
    return tmp_path


def set_version(repo: Path, version: str) -> None:
    (repo / "pyproject.toml").write_text(f'[project]\nversion = "{version}"\n')
    git(repo, "add", "pyproject.toml")
    git(repo, "commit", "-q", "-m", f"chore: release {version}")


def bring_to_main(repo: Path) -> None:
    git(repo, "update-ref", "refs/remotes/origin/main", "HEAD")


def update(
    repo: Path,
    number: int,
    title: str = UPDATE,
    commits: Sequence[Mapping[str, str]] = ({},),
) -> None:
    """Merges one of Dependabot's pull requests, with a commit for each of `commits`: what that
    one has that differs from a commit of Dependabot's own."""
    branch = f"dependabot/uv/{number}"
    git(repo, "switch", "-q", "-c", branch)
    for differs in commits:
        with mock.patch.dict(os.environ, {**DEPENDABOT, **differs}):
            git(repo, "commit", "-q", "--allow-empty", "-m", "wip")
    git(repo, "switch", "-q", "develop")
    message = f"Merge pull request #{number} from rgoshen/{branch}\n\n{title}"
    git(repo, "merge", "-q", "--no-ff", branch, "-m", message)


def add_migration(repo: Path, name: str = "0013_more.py") -> None:
    migration = repo / "migrations" / "versions" / name
    migration.parent.mkdir(parents=True, exist_ok=True)
    migration.write_text("revision = '0013'\n")
    git(repo, "add", "migrations")
    # What is staged goes into the pull request's first commit.
    merge(repo, 30, "chore: tidy the tables")


def run(repo: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, str(SCRIPT), *arguments]
    return subprocess.run(command, cwd=repo, capture_output=True, text=True, check=False)


def decide(repo: Path, *arguments: str) -> str:
    result = run(repo, *arguments)
    assert result.returncode == 0, result.stderr
    assert result.stdout.count("\n") == 1
    return result.stdout.strip()


@pytest.mark.parametrize(
    ("updates", "others", "answer"),
    [
        # Each row of the table.
        ([UPDATE], [], "release"),
        ([UPDATE], [OWN], "wait"),
        ([], [OWN], "nothing"),
        ([TOOL], [], "level"),
        ([], ["docs: say more"], "nothing"),
        ([], [], "nothing"),
        ([TOOL], [OWN], "nothing"),
        ([TOOL, UPDATE], ["docs: say more", "ci: check more"], "release"),
        # What people would notice.
        ([UPDATE], ["fix: keep the order"], "wait"),
        ([UPDATE], ["perf(web): draw faster"], "wait"),
        ([UPDATE], ["refactor!: move the settings"], "wait"),
        # An update people must act on waits too.
        (["fix(deps)!: update `pillow` to 14.0.0"], [], "wait"),
        (["build(deps)!: update `node` to 26"], [], "wait"),
        # A title that does not say what it is may be anything.
        ([UPDATE], ["Show more"], "wait"),
        ([UPDATE], ["feature: show more"], "wait"),
        ([TOOL], ['Revert "docs: say more"'], "nothing"),
        (["Bump fastapi from 1 to 2"], [], "nothing"),
        ([UPDATE, "Bump fastapi from 1 to 2"], [], "wait"),
    ],
)
def test_what_was_merged_since_the_last_release_decides(
    repo: Path, updates: list[str], others: list[str], answer: str
) -> None:
    for number, title in enumerate(updates, 10):
        update(repo, number, title)
    for number, title in enumerate(others, 20):
        merge(repo, number, title, "feat: named wrongly inside")

    assert decide(repo) == answer


@pytest.mark.parametrize(
    ("titles", "answer"), [([UPDATE], "wait"), ([TOOL], "nothing"), ([], "nothing")]
)
def test_a_new_migration_is_a_persons_whatever_its_title(
    repo: Path, titles: list[str], answer: str
) -> None:
    add_migration(repo)
    for number, title in enumerate(titles, 10):
        update(repo, number, title)

    assert decide(repo) == answer


def test_a_migration_under_a_new_name_is_a_new_one(repo: Path) -> None:
    add_migration(repo, "0012_old.py")
    set_version(repo, "0.2.0")
    git(repo, "tag", "v0.2.0")
    bring_to_main(repo)
    git(repo, "mv", "migrations/versions/0012_old.py", "migrations/versions/0013_new.py")
    merge(repo, 31, "chore: rename")
    update(repo, 10)

    assert decide(repo) == "wait"


@pytest.mark.parametrize(("titles", "answer"), [([UPDATE], "wait"), ([TOOL], "nothing")])
def test_a_commit_that_no_pull_request_brought_is_a_persons(
    repo: Path, titles: list[str], answer: str
) -> None:
    git(repo, "commit", "-q", "--allow-empty", "-m", "fix: pushed straight to develop")
    for number, title in enumerate(titles, 10):
        update(repo, number, title)

    assert decide(repo) == answer


@pytest.mark.parametrize(("titles", "answer"), [([UPDATE], "wait"), ([TOOL], "nothing")])
def test_a_commit_that_only_reads_as_a_merge_is_a_persons(
    repo: Path, titles: list[str], answer: str
) -> None:
    """As `git cherry-pick -m 1` leaves: the message of a merge, on a commit with one parent."""
    message = "Merge pull request #9 from rgoshen/feature/9\n\nfeat: show more"
    git(repo, "commit", "-q", "--allow-empty", "-m", message)
    for number, title in enumerate(titles, 10):
        update(repo, number, title)

    assert decide(repo) == answer


def test_a_merge_that_no_pull_request_made_is_a_persons(repo: Path) -> None:
    git(repo, "switch", "-q", "-c", "other")
    git(repo, "commit", "-q", "--allow-empty", "-m", "wip")
    git(repo, "switch", "-q", "develop")
    git(repo, "merge", "-q", "--no-ff", "other", "-m", "chore: merge it back")
    update(repo, 10)

    assert decide(repo) == "wait"


@pytest.mark.parametrize(
    "title",
    [
        "feat: show more",
        "feat(deps): read a new format",
        "fix: keep the order",
        "fix(web): keep the order",
        "chore(deps): tidy",
        "build: tidy",
    ],
)
def test_dependabots_branch_under_any_other_title_is_a_persons_work(repo: Path, title: str) -> None:
    update(repo, 10, title)

    assert decide(repo) == "nothing"
    update(repo, 11)
    assert decide(repo) == "wait"


@pytest.mark.parametrize("title", [UPDATE, TOOL])
@pytest.mark.parametrize(
    "commits",
    [
        [ADDED],
        [AMENDED],
        [EDITED_ON_GITHUB],
        [{}, ADDED, {}],
    ],
    ids=["a person's", "amended", "edited on GitHub", "one among Dependabot's"],
)
def test_an_update_with_a_persons_commit_is_a_persons_work(
    repo: Path, title: str, commits: list[dict[str, str]]
) -> None:
    update(repo, 10, title, commits)

    assert decide(repo) == "nothing"
    update(repo, 11)
    assert decide(repo) == "wait"


def update_brought_up_to_date(repo: Path, number: int, title: str, added: str = "") -> None:
    """Merges one of Dependabot's pull requests that a person merged develop into, as
    `gh pr update-branch` does. `added` is a file that the person put in that merge."""
    branch = f"dependabot/uv/{number}"
    git(repo, "switch", "-q", "-c", branch)
    with mock.patch.dict(os.environ, DEPENDABOT):
        git(repo, "commit", "-q", "--allow-empty", "-m", "wip")
    git(repo, "switch", "-q", "develop")
    merge(repo, number + 100, "docs: say more")
    git(repo, "switch", "-q", branch)
    with mock.patch.dict(os.environ, ADDED):
        git(repo, "merge", "-q", "--no-ff", "--no-commit", "develop")
        if added:
            (repo / added).write_text("by hand\n")
            git(repo, "add", added)
        git(repo, "commit", "-q", "-m", "Merge branch 'develop'")
    git(repo, "switch", "-q", "develop")
    message = f"Merge pull request #{number} from rgoshen/{branch}\n\n{title}"
    git(repo, "merge", "-q", "--no-ff", branch, "-m", message)


@pytest.mark.parametrize(
    ("title", "added", "answer"),
    [
        (TOOL, "", "level"),
        (UPDATE, "", "release"),
        (TOOL, "extra.txt", "nothing"),
        (UPDATE, "extra.txt", "nothing"),
    ],
)
def test_only_bringing_an_update_up_to_date_leaves_it_dependabots(
    repo: Path, title: str, added: str, answer: str
) -> None:
    update_brought_up_to_date(repo, 10, title, added)

    assert decide(repo) == answer


def test_a_forks_branch_is_not_dependabots(repo: Path) -> None:
    update(repo, 10)
    message = f"Merge pull request #10 from someone/dependabot/uv/10\n\n{UPDATE}"
    git(repo, "commit", "-q", "--amend", "-m", message)

    assert decide(repo) == "nothing"


@pytest.mark.parametrize(
    ("title", "after", "with_the_next"),
    [
        ("chore: revert the update of `ruff`", "level", "release"),
        ("fix: revert the update of `ruff`", "nothing", "wait"),
    ],
)
def test_the_title_of_a_tools_revert_decides_what_follows(
    repo: Path, title: str, after: str, with_the_next: str
) -> None:
    """CONTRIBUTING.md asks for `chore:`: `fix:` would stop the releases that go out by
    themselves."""
    update(repo, 10, TOOL)
    merge(repo, 20, title, branch="bugfix/revert")

    assert decide(repo) == after
    update(repo, 11)
    assert decide(repo) == with_the_next


def test_an_update_that_main_already_has_is_not_brought_again(repo: Path) -> None:
    update(repo, 10, TOOL)
    bring_to_main(repo)

    assert decide(repo) == "nothing"


def test_an_update_that_main_has_but_no_release_is_still_released(repo: Path) -> None:
    update(repo, 10)
    bring_to_main(repo)

    assert decide(repo) == "release"


def into_main(repo: Path, title: str, adds: str = "") -> None:
    """Merges an urgent fix into main, which develop does not have."""
    git(repo, "switch", "-q", "-c", "main", "origin/main")
    if adds:
        (repo / adds).parent.mkdir(parents=True, exist_ok=True)
        (repo / adds).write_text("new\n")
        git(repo, "add", adds)
    # What is staged goes into the pull request's first commit.
    git(repo, "switch", "-q", "-c", "hotfix/0.1.1")
    git(repo, "commit", "-q", "--allow-empty", "-m", "wip")
    git(repo, "switch", "-q", "main")
    message = f"Merge pull request #40 from rgoshen/hotfix/0.1.1\n\n{title}"
    git(repo, "merge", "-q", "--no-ff", "hotfix/0.1.1", "-m", message)
    bring_to_main(repo)
    git(repo, "switch", "-q", "develop")


@pytest.mark.parametrize(("titles", "answer"), [([UPDATE], "wait"), ([TOOL], "nothing")])
@pytest.mark.parametrize(
    ("title", "adds"),
    [
        ("fix: stop the crash", ""),
        ("Stop the crash", ""),
        ("chore: tidy the tables", "migrations/versions/0013_more.py"),
    ],
    ids=["a fix", "an unknown title", "a migration"],
)
def test_a_persons_work_that_only_main_has_is_not_published_unasked(
    repo: Path, title: str, adds: str, titles: list[str], answer: str
) -> None:
    """A hotfix with no new version is published by whatever release comes next."""
    into_main(repo, title, adds)
    for number, update_title in enumerate(titles, 10):
        update(repo, number, update_title)

    assert decide(repo) == answer


@pytest.mark.parametrize(("titles", "answer"), [([UPDATE], "wait"), ([TOOL], "nothing")])
def test_a_commit_pushed_to_main_is_a_persons(repo: Path, titles: list[str], answer: str) -> None:
    git(repo, "switch", "-q", "-c", "main", "origin/main")
    git(repo, "commit", "-q", "--allow-empty", "-m", "fix: pushed straight to main")
    bring_to_main(repo)
    git(repo, "switch", "-q", "develop")
    for number, title in enumerate(titles, 10):
        update(repo, number, title)

    assert decide(repo) == answer


def test_bringing_main_level_is_nothing_of_a_persons(repo: Path) -> None:
    """Its merge is only in main, as develop had moved on and was not moved to it."""
    update(repo, 10, TOOL)
    git(repo, "branch", "release/0.1.0")
    git(repo, "switch", "-q", "-c", "main", "origin/main")
    message = "Merge pull request #11 from rgoshen/release/0.1.0\n\nchore: bring develop to main"
    git(repo, "merge", "-q", "--no-ff", "release/0.1.0", "-m", message)
    bring_to_main(repo)
    git(repo, "switch", "-q", "develop")

    update(repo, 12, TOOL)
    assert decide(repo) == "level"
    update(repo, 13)
    assert decide(repo) == "release"


def test_after_main_was_brought_level_only_newer_work_counts(repo: Path) -> None:
    update(repo, 10, TOOL)
    git(repo, "branch", "release/0.1.0")
    git(repo, "switch", "-q", "-c", "main", "v0.1.0")
    message = "Merge pull request #11 from rgoshen/release/0.1.0\n\nchore: bring develop to main"
    git(repo, "merge", "-q", "--no-ff", "release/0.1.0", "-m", message)
    bring_to_main(repo)
    git(repo, "switch", "-q", "develop")
    git(repo, "merge", "-q", "--ff-only", "main")

    assert decide(repo) == "nothing"
    update(repo, 12)
    assert decide(repo) == "release"


def closed_release(repo: Path) -> str:
    """The head of a release's pull request prepared from develop as it now is, and then closed: its
    branch is gone, and its commits are still in the repository."""
    git(repo, "switch", "-q", "-c", "release/next")
    git(repo, "commit", "-q", "--allow-empty", "-m", "chore: release 0.1.1")
    head = git(repo, "rev-parse", "HEAD").strip()
    git(repo, "switch", "-q", "develop")
    git(repo, "branch", "-q", "-D", "release/next")
    return head


def test_an_update_merged_while_a_release_was_open_is_not_hidden_by_closing_it(
    repo: Path,
) -> None:
    update(repo, 10)
    git(repo, "switch", "-q", "-c", "release/0.1.1")
    git(repo, "commit", "-q", "--allow-empty", "-m", "chore: release 0.1.1")
    opened = git(repo, "rev-parse", "HEAD").strip()
    git(repo, "switch", "-q", "develop")
    update(repo, 11)
    git(repo, "branch", "-q", "-D", "release/0.1.1")

    assert decide(repo, f"--closed-head={opened}") == "release"


@pytest.mark.parametrize(
    ("title", "others", "answer"),
    [(UPDATE, [], "release"), (UPDATE, [OWN], "wait"), (TOOL, [], "level")],
)
def test_a_closed_release_stays_closed_until_an_update_it_did_not_have_is_merged(
    repo: Path, title: str, others: list[str], answer: str
) -> None:
    update(repo, 10, title)
    for number, other in enumerate(others, 20):
        merge(repo, number, other)
    head = closed_release(repo)

    assert decide(repo, f"--closed-head={head}") == "nothing"
    update(repo, 11, title)
    assert decide(repo, f"--closed-head={head}") == answer
    assert decide(repo, f"--closed-head={closed_release(repo)}") == "nothing"


def test_an_update_nobody_notices_does_not_reopen_a_closed_release(repo: Path) -> None:
    update(repo, 10)
    head = closed_release(repo)
    update(repo, 11, TOOL)
    merge(repo, 12, OWN)

    assert decide(repo, f"--closed-head={head}") == "nothing"


@pytest.mark.parametrize("head", ["", "yesterday", "HEAD", "--all", "0" * 40])
def test_a_closed_head_that_can_not_be_read_is_an_error(repo: Path, head: str) -> None:
    update(repo, 10)

    result = run(repo, f"--closed-head={head}")

    assert result.returncode != 0
    assert result.stdout == ""


@pytest.mark.parametrize("title", [UPDATE, TOOL])
def test_a_release_in_main_that_was_never_published_is_an_error(repo: Path, title: str) -> None:
    """Anything merged into main then would publish it again, so nothing is decided."""
    git(repo, "switch", "-q", "-c", "release/0.2.0")
    set_version(repo, "0.2.0")
    bring_to_main(repo)
    git(repo, "switch", "-q", "develop")
    update(repo, 10, title)

    result = run(repo)

    assert result.returncode == 1
    assert "0.2.0 is not published" in result.stderr
    assert result.stdout == ""


def test_a_version_in_develop_that_was_never_published_is_an_error(repo: Path) -> None:
    set_version(repo, "0.2.0")
    update(repo, 10)

    result = run(repo)

    assert result.returncode == 1
    assert "0.2.0 is not published" in result.stderr
    assert result.stdout == ""


def test_a_release_that_is_not_in_develop_is_an_error(repo: Path) -> None:
    git(repo, "switch", "-q", "-c", "hotfix/0.1.1")
    set_version(repo, "0.1.1")
    git(repo, "tag", "v0.1.1")
    bring_to_main(repo)
    git(repo, "switch", "-q", "develop")
    update(repo, 10)

    result = run(repo)

    assert result.returncode == 1
    assert "0.1.1 is not in this branch" in result.stderr
    assert "CONTRIBUTING.md, 'If the daily run fails'" in result.stderr
    assert result.stdout == ""


def test_without_main_there_is_no_answer(repo: Path) -> None:
    update(repo, 10)
    git(repo, "update-ref", "-d", "refs/remotes/origin/main")

    result = run(repo)

    assert result.returncode != 0
    assert result.stdout == ""
