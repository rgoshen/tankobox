"""Preparing a release, on a small repository of its own: see CONTRIBUTING.md, "Make a release"."""

import datetime
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[2]
SCRIPT = ROOT / ".github" / "scripts" / "prepare_release.py"
VERSIONED = ["pyproject.toml", "uv.lock", "Dockerfile", "compose.example.yml"]
PULL = "https://github.com/rgoshen/tankobox/pull"


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    shutil.copy(ROOT / "cliff.toml", tmp_path)
    at_version(tmp_path, "0.1.0")
    (tmp_path / "CHANGELOG.md").write_text(
        "# Changelog\n\nWhat changed.\n\n## [0.1.0] - 2026-12-25\n\nFirst.\n"
    )
    (tmp_path / "SUMMARY.md").write_text("# Summary\n\n## [2026-12-25 16:30] Commit Summary\n")
    git(tmp_path, "init", "-q", "-b", "develop")
    git(tmp_path, "add", ".")
    git(tmp_path, "commit", "-q", "-m", "chore: release 0.1.0")
    git(tmp_path, "tag", "v0.1.0")
    return tmp_path


def at_version(repo: Path, version: str) -> None:
    """Copies the real files, whatever version they are at now, as they were at this one."""
    now = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]
    for name in VERSIONED:
        text = (ROOT / name).read_text()
        for form in ('name = "tankobox"\nversion = "{}"', "ARG VERSION={}", "tankobox:{}"):
            text = text.replace(form.format(now), form.format(version))
        (repo / name).write_text(text)


def git(repo: Path, *arguments: str) -> str:
    identity = ["-c", "user.name=Test", "-c", "user.email=test@example.com"]
    command = ["git", *identity, "-c", "commit.gpgsign=false", *arguments]
    return subprocess.run(command, cwd=repo, check=True, capture_output=True, text=True).stdout


def merge(repo: Path, number: int, title: str, *commits: str) -> None:
    """Merges a pull request as GitHub does, with its title in the merge commit's body."""
    branch = f"feature/{number}"
    git(repo, "switch", "-q", "-c", branch)
    for message in commits or ("wip",):
        git(repo, "commit", "-q", "--allow-empty", "-m", message)
    git(repo, "switch", "-q", "develop")
    message = f"Merge pull request #{number} from rgoshen/{branch}\n\n{title}"
    git(repo, "merge", "-q", "--no-ff", branch, "-m", message)


def prepare(repo: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    environment = {**os.environ, "PATH": f"{Path(sys.executable).parent}:{os.environ['PATH']}"}
    command = [sys.executable, str(SCRIPT), *arguments]
    return subprocess.run(
        command, cwd=repo, env=environment, capture_output=True, text=True, check=False
    )


def test_a_new_feature_raises_minor_everywhere_and_is_listed_by_its_title(repo: Path) -> None:
    merge(repo, 7, "fix: keep the order of a list", "fix: something only we understand")
    merge(repo, 8, "feat(web): show more", "feat: part one", "test: part two")
    merge(repo, 9, "docs: say more")

    result = prepare(repo)

    assert result.returncode == 0, result.stderr
    assert result.stdout == "0.2.0\n"
    assert tomllib.loads((repo / "pyproject.toml").read_text())["project"]["version"] == "0.2.0"
    locked = tomllib.loads((repo / "uv.lock").read_text())["package"]
    assert [p["version"] for p in locked if p["name"] == "tankobox"] == ["0.2.0"]
    assert "\nARG VERSION=0.2.0\n" in (repo / "Dockerfile").read_text()
    assert "image: ghcr.io/rgoshen/tankobox:0.2.0\n" in (repo / "compose.example.yml").read_text()
    today = datetime.datetime.now(datetime.UTC).date()
    assert (repo / "CHANGELOG.md").read_text() == (
        "# Changelog\n\nWhat changed.\n\n"
        f"## [0.2.0] - {today}\n\n"
        f"### Added\n\n- Show more ([#8]({PULL}/8)).\n\n"
        f"### Fixed\n\n- Keep the order of a list ([#7]({PULL}/7)).\n\n"
        "## [0.1.0] - 2026-12-25\n\nFirst.\n"
    )
    assert "**Scope:** release 0.2.0" in (repo / "SUMMARY.md").read_text().split("## [")[1]


def test_only_fixes_raise_patch(repo: Path) -> None:
    merge(repo, 7, "fix: keep the order", "feat: named wrongly inside")

    assert prepare(repo).stdout == "0.1.1\n"


def test_a_change_people_must_act_on_raises_minor_before_1_0_and_says_so(repo: Path) -> None:
    merge(repo, 7, "fix!: move the settings")

    assert prepare(repo).stdout == "0.2.0\n"
    assert "- **You need to act:** Move the settings" in (repo / "CHANGELOG.md").read_text()


def test_nothing_for_people_to_notice_is_nothing_to_release(repo: Path) -> None:
    merge(repo, 7, "docs: say more", "feat: named wrongly inside")

    result = prepare(repo)

    assert result.returncode == 1
    assert "Nothing to release" in result.stderr
    assert git(repo, "status", "--short") == ""


def test_a_version_can_be_chosen(repo: Path) -> None:
    merge(repo, 7, "feat: show more")

    assert prepare(repo, "1.0.0").stdout == "1.0.0\n"
    assert "## [1.0.0] - " in (repo / "CHANGELOG.md").read_text()


@pytest.mark.parametrize("version", ["0.1.0", "0.0.9", "v0.2.0", "0.2", "0.2.0-rc1", "0.2.0\nx"])
def test_a_version_that_is_not_a_later_one_is_refused(repo: Path, version: str) -> None:
    merge(repo, 7, "feat: show more")

    result = prepare(repo, version)

    assert result.returncode == 1
    assert "later version" in result.stderr
    assert git(repo, "status", "--short") == ""


def hotfix(repo: Path) -> None:
    """Releases 0.1.1 on main, from the commit of 0.1.0, after develop has moved on."""
    git(repo, "switch", "-q", "-c", "hotfix/0.1.1", "v0.1.0")
    at_version(repo, "0.1.1")
    git(repo, "commit", "-q", "-am", "fix: stop the crash")
    git(repo, "switch", "-q", "-c", "main", "v0.1.0")
    message = "Merge pull request #8 from rgoshen/hotfix/0.1.1\n\nfix: stop the crash"
    git(repo, "merge", "-q", "--no-ff", "hotfix/0.1.1", "-m", message)
    git(repo, "tag", "v0.1.1")
    git(repo, "switch", "-q", "develop")


def test_after_an_urgent_fix_only_what_it_did_not_have_is_listed(repo: Path) -> None:
    merge(repo, 7, "feat: from before the fix")
    hotfix(repo)
    git(repo, "merge", "-q", "--no-ff", "main", "-m", "chore: merge release 0.1.1 back")
    merge(repo, 9, "feat: from after the fix")

    assert prepare(repo).stdout == "0.2.0\n"
    newest = (repo / "CHANGELOG.md").read_text().split("## [")[1]
    assert "From before the fix" in newest
    assert "From after the fix" in newest
    assert "Stop the crash" not in newest


def test_a_release_that_is_not_back_in_develop_stops_the_next_one(repo: Path) -> None:
    merge(repo, 7, "feat: show more")
    hotfix(repo)

    result = prepare(repo)

    assert result.returncode == 1
    assert "0.1.1 is not in this branch" in result.stderr
    assert git(repo, "status", "--short") == ""


def test_an_urgent_fix_gets_a_section_to_write_in(repo: Path) -> None:
    git(repo, "switch", "-q", "-c", "hotfix/0.1.1")
    git(repo, "commit", "-q", "--allow-empty", "-m", "fix: stop the crash")

    assert prepare(repo, "0.1.1").stdout == "0.1.1\n"
    today = datetime.datetime.now(datetime.UTC).date()
    section = f"## [0.1.1] - {today}\n\n### Fixed\n\n\n## [0.1.0]"
    assert section in (repo / "CHANGELOG.md").read_text()


def test_a_release_that_upgrades_the_database_says_so(repo: Path) -> None:
    (repo / "migrations" / "versions").mkdir(parents=True)
    (repo / "migrations" / "versions" / "0013_more.py").write_text("")
    git(repo, "add", ".")
    git(repo, "commit", "-q", "-m", "feat: a new table")
    merge(repo, 7, "feat: show more")

    assert prepare(repo).returncode == 0
    newest = (repo / "CHANGELOG.md").read_text().split("## [")[1]
    assert newest.index("upgrades the database") < newest.index("### Added")


def test_a_change_people_must_act_on_counts_whatever_its_type(repo: Path) -> None:
    merge(repo, 7, "refactor!: move the settings")

    assert prepare(repo).stdout == "0.2.0\n"
    newest = (repo / "CHANGELOG.md").read_text().split("## [")[1]
    assert "### Changed\n\n- **You need to act:** Move the settings" in newest


def test_a_release_that_was_never_published_stops_the_next_one(repo: Path) -> None:
    merge(repo, 7, "feat: show more")
    assert prepare(repo).returncode == 0
    git(repo, "commit", "-q", "-am", "chore: release 0.2.0")
    merge(repo, 8, "fix: keep the order")

    result = prepare(repo)

    assert result.returncode == 1
    assert "0.2.0 is not published" in result.stderr
    assert git(repo, "status", "--short") == ""
