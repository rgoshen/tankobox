"""The steps of "Prepare release" and "Publish release" that open, merge and publish with nobody
looking, run as GitHub would with stand-ins for its programs: see CONTRIBUTING.md, "Make a
release"."""

import ast
import json
import os
import re
import subprocess
import tomllib
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from git_repo import git
from workflows import ROOT, WORKFLOWS, actions, jobs, script, step

PREPARE = "prepare-release.yml"
DECIDE = "Decide what develop needs"
PUSH = "Push the branch and describe its pull request"
OPEN = "Open it, and let it merge if no person has to read it"
LEVEL = "Move develop to the release, or open a pull request if it has newer work"

# Answers `gh pr list` as GitHub would, from the file of the state asked for, through the real jq.
PULL_REQUESTS = """
state=open
case "$*" in *"--state closed"*) state=closed ;; esac
while [ "$1" != --jq ]; do shift; done
jq -r "$2" "$PULLS/$state"
"""


@pytest.fixture
def work(tmp_path: Path) -> Path:
    """develop, with an origin that has it."""
    origin = tmp_path / "origin.git"
    git(tmp_path, "init", "-q", "--bare", str(origin))
    folder = tmp_path / "work"
    git(tmp_path, "init", "-q", "-b", "develop", str(folder))
    (folder / "CHANGELOG.md").write_text("# Changelog\n\n## [0.1.0]\n\nFirst.\n")
    git(folder, "add", "CHANGELOG.md")
    git(folder, "commit", "-q", "-m", "chore: release 0.1.0")
    git(folder, "remote", "add", "origin", str(origin))
    git(folder, "push", "-q", "origin", "develop")
    return folder


URL = "https://github.com/rgoshen/tankobox/pull/7"
MERGES_ITSELF = "This merges by itself once its checks pass."
AUTO_MERGE = {"mergeMethod": "MERGE"}


def hours_ago(hours: int) -> str:
    """A time as GitHub writes it."""
    return (datetime.now(UTC) - timedelta(hours=hours)).strftime("%Y-%m-%dT%H:%M:%SZ")


def pull(**fields: Any) -> dict[str, Any]:
    return {
        "url": URL,
        "number": 7,
        "createdAt": hours_ago(0),
        "headRefName": "release/0.2.0",
        "isCrossRepository": False,
        "mergedAt": None,
        "closedAt": None,
        "body": "Merging this releases 0.2.0.",
        "autoMergeRequest": None,
        **fields,
    }


def outputs(path: Path) -> dict[str, str]:
    """What a step wrote to GITHUB_OUTPUT."""
    found: dict[str, str] = {}
    lines = iter(path.read_text().splitlines())
    for line in lines:
        if heredoc := re.fullmatch(r"(\w+)<<(.+)", line):
            value = list(iter(lambda: next(lines), heredoc[2]))
            found[heredoc[1]] = "\n".join(value)
        else:
            name, _, value = line.partition("=")
            found[name] = value
    return found


def decide_step(
    tmp_path: Path,
    work: Path,
    event: str = "schedule",
    opened: list[dict[str, Any]] | None = None,
    closed: list[dict[str, Any]] | None = None,
) -> tuple[subprocess.CompletedProcess[str], list[str], dict[str, str]]:
    (tmp_path / "open").write_text(json.dumps(opened or []))
    (tmp_path / "closed").write_text(json.dumps(closed or []))
    output = tmp_path / "output"
    output.touch()
    result, calls = step(
        tmp_path,
        PREPARE,
        "prepare",
        DECIDE,
        {"gh": PULL_REQUESTS, "python3": "echo level", "uv": "exit 1"},
        cwd=work,
        EVENT=event,
        PULLS=str(tmp_path),
        GITHUB_OUTPUT=str(output),
    )
    return result, calls, outputs(output)


def decisions(calls: list[str]) -> list[str]:
    return [call for call in calls if call.startswith(("python3 ", "uv "))]


# With the runner's own Python: nothing that updates itself unread has run by then.
ASK = "python3 .github/scripts/decide_release.py"


def test_the_schedule_asks_what_develop_needs(tmp_path: Path, work: Path) -> None:
    result, calls, output = decide_step(tmp_path, work)

    assert result.returncode == 0, result.stderr
    assert output == {"answer": "level"}
    assert decisions(calls) == [ASK]


def pull_request_head(work: Path, number: int) -> str:
    """A commit that origin has only as a pull request's head, its branch being deleted."""
    git(work, "switch", "-q", "--detach")
    git(work, "commit", "-q", "--allow-empty", "-m", f"chore: release for {number}")
    sha = head(work)
    git(work, "push", "-q", "origin", f"{sha}:refs/pull/{number}/head")
    git(work, "switch", "-q", "develop")
    return sha


def test_it_is_given_the_head_of_the_release_that_was_closed_last(
    tmp_path: Path, work: Path
) -> None:
    last = pull_request_head(work, 12)
    pull_request_head(work, 11)
    closed = [
        pull(number=10, closedAt="2026-01-02T00:00:00Z"),
        pull(number=12, closedAt="2026-01-05T00:00:00Z"),
        pull(number=11, closedAt="2026-01-03T00:00:00Z"),
        # None of these is a release that a person closed.
        pull(number=13, closedAt="2026-02-01T00:00:00Z", mergedAt="2026-02-01T00:00:00Z"),
        pull(number=14, closedAt="2026-02-02T00:00:00Z", isCrossRepository=True),
        pull(number=15, closedAt="2026-02-03T00:00:00Z", headRefName="hotfix/0.1.1"),
    ]

    result, calls, _ = decide_step(tmp_path, work, closed=closed)

    assert result.returncode == 0, result.stderr
    assert decisions(calls) == [f"{ASK} --closed-head={last}"]


def test_a_closed_release_whose_head_can_not_be_fetched_fails_the_run(
    tmp_path: Path, work: Path
) -> None:
    closed = [pull(number=99, closedAt="2026-01-02T00:00:00Z")]

    result, calls, output = decide_step(tmp_path, work, closed=closed)

    assert result.returncode != 0
    assert decisions(calls) == []
    assert output == {}


def test_a_hotfix_goes_first(tmp_path: Path, work: Path) -> None:
    """A release now would take its version."""
    git(work, "push", "-q", "origin", "develop:hotfix/0.1.1")

    result, calls, output = decide_step(tmp_path, work)

    assert result.returncode == 0, result.stderr
    assert output == {"answer": "nothing"}
    assert decisions(calls) == []
    assert "::warning::refs/heads/hotfix/0.1.1 goes first" in result.stdout


def test_by_hand_a_release_can_be_prepared_beside_a_hotfix(tmp_path: Path, work: Path) -> None:
    git(work, "push", "-q", "origin", "develop:hotfix/0.1.1")

    result, _, output = decide_step(tmp_path, work, event="workflow_dispatch")

    assert result.returncode == 0, result.stderr
    assert output == {"answer": "wait"}


def test_a_stuck_release_still_fails_while_there_is_a_hotfix(tmp_path: Path, work: Path) -> None:
    push_release_branch(work)
    git(work, "push", "-q", "origin", "develop:hotfix/0.1.1")

    result, _, _ = decide_step(tmp_path, work)

    assert result.returncode == 1
    assert "::error::release/0.2.0 has no open pull request" in result.stdout


def test_by_hand_it_is_a_release_that_waits(tmp_path: Path, work: Path) -> None:
    result, calls, output = decide_step(tmp_path, work, event="workflow_dispatch")

    assert result.returncode == 0, result.stderr
    assert output == {"answer": "wait"}
    assert calls == []


def push_release_branch(work: Path) -> None:
    git(work, "push", "-q", "origin", "develop:release/0.2.0")


def test_by_hand_a_release_branch_is_an_error(tmp_path: Path, work: Path) -> None:
    push_release_branch(work)

    result, _, output = decide_step(tmp_path, work, event="workflow_dispatch")

    assert result.returncode == 1
    assert "::error::refs/heads/release/0.2.0 exists" in result.stdout
    assert output == {}


@pytest.mark.parametrize(
    "waiting",
    [
        # One that waits for a person, however long.
        pull(createdAt=hours_ago(1000)),
        pull(body=MERGES_ITSELF, autoMergeRequest=AUTO_MERGE, createdAt=hours_ago(5)),
    ],
    ids=["waits for a person", "has time to merge"],
)
def test_a_release_that_is_being_prepared_ends_the_run_quietly(
    tmp_path: Path, work: Path, waiting: dict[str, Any]
) -> None:
    push_release_branch(work)

    result, calls, output = decide_step(tmp_path, work, opened=[waiting])

    assert result.returncode == 0, result.stderr
    assert output == {"answer": "nothing"}
    assert decisions(calls) == []


@pytest.mark.parametrize("opened", [[], [pull(isCrossRepository=True)]])
def test_a_branch_with_no_pull_request_fails_each_run(
    tmp_path: Path, work: Path, opened: list[dict[str, Any]]
) -> None:
    push_release_branch(work)

    result, _, output = decide_step(tmp_path, work, opened=opened)

    assert result.returncode == 1
    assert "::error::release/0.2.0 has no open pull request" in result.stdout
    assert output == {}


def test_a_release_that_was_not_set_to_merge_by_itself_fails_each_run(
    tmp_path: Path, work: Path
) -> None:
    push_release_branch(work)
    stuck = pull(body=MERGES_ITSELF, createdAt=hours_ago(30))

    result, _, output = decide_step(tmp_path, work, opened=[stuck])

    assert result.returncode == 1
    assert f"::error::release/0.2.0 is not set to merge by itself: {URL}" in result.stdout
    assert output == {}


def test_a_release_that_should_have_merged_by_now_fails_each_run(
    tmp_path: Path, work: Path
) -> None:
    """As after a failed check or a conflict, which would otherwise hold up every later release."""
    push_release_branch(work)
    held = pull(body=MERGES_ITSELF, autoMergeRequest=AUTO_MERGE, createdAt=hours_ago(7))

    result, calls, output = decide_step(tmp_path, work, opened=[held])

    assert result.returncode == 1
    assert f"::error::{URL} has not merged in 6 hours" in result.stdout
    assert output == {}
    assert decisions(calls) == []


def test_not_reaching_the_branches_fails(tmp_path: Path, work: Path) -> None:
    git(work, "remote", "set-url", "origin", str(tmp_path / "gone"))

    result, calls, output = decide_step(tmp_path, work)

    assert result.returncode != 0
    assert output == {}
    assert calls == []


# Stands in for uv: the version that is, or the next release's files and its version.
PREPARING = r"""
case "$*" in
  "version --short") echo 0.1.0 ;;
  *prepare_release.py*)
    if [ -n "$FAILS" ]; then exit 1; fi
    cat > CHANGELOG.md <<'CHANGES'
# Changelog

## [0.2.0] - 2026-01-01

- Show $(more).

## [0.1.0]

First.
CHANGES
    echo 0.2.0
    ;;
esac
"""


def push_step(
    tmp_path: Path, work: Path, answer: str, **environment: str
) -> tuple[subprocess.CompletedProcess[str], list[str], dict[str, str]]:
    output = tmp_path / "output"
    output.touch()
    result, calls = step(
        tmp_path,
        PREPARE,
        "prepare",
        PUSH,
        {"uv": PREPARING},
        cwd=work,
        ANSWER=answer,
        GITHUB_OUTPUT=str(output),
        RUNNER_TEMP=str(tmp_path),
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_NOSYSTEM="1",
        **{"EVENT": "schedule", "VERSION": "", "FAILS": "", **environment},
    )
    return result, calls, outputs(output)


def pushed(work: Path, branch: str) -> str:
    return git(work, "ls-remote", "origin", f"refs/heads/{branch}").split("\t")[0]


def head(work: Path) -> str:
    return git(work, "rev-parse", "HEAD").strip()


def test_bringing_main_level_pushes_develop_as_it_is(tmp_path: Path, work: Path) -> None:
    before = head(work)

    result, _, output = push_step(tmp_path, work, "level")

    assert result.returncode == 0, result.stderr
    assert head(work) == before
    assert pushed(work, "release/0.1.0") == before
    assert output["version"] == "0.1.0"
    assert output["sha"] == before
    assert output["title"] == "chore: bring develop to main"
    assert output["body"].startswith("This merges by itself once its checks pass.")
    assert "nothing is published" in output["body"]
    assert "First." not in output["body"]


@pytest.mark.parametrize(
    ("answer", "starts", "says"),
    [
        ("release", "This merges by itself", "releases 0.2.0"),
        ("wait", "Merging this releases 0.2.0", "It waits for you, as `develop` has more"),
    ],
)
def test_a_release_is_committed_and_described(
    tmp_path: Path, work: Path, answer: str, starts: str, says: str
) -> None:
    before = head(work)

    result, _, output = push_step(tmp_path, work, answer)

    assert result.returncode == 0, result.stderr
    assert git(work, "log", "--format=%s %P", "-1").strip() == f"chore: release 0.2.0 {before}"
    assert pushed(work, "release/0.2.0") == head(work) == output["sha"]
    assert output["version"] == "0.2.0"
    assert output["title"] == "chore: release 0.2.0"
    assert output["body"].startswith(starts)
    assert says in output["body"]
    assert "- Show $(more)." in output["body"]
    assert "First." not in output["body"]
    assert "Approve workflows" not in output["body"]
    assert ("waits for you" in output["body"]) == (answer == "wait")


def test_by_hand_the_chosen_version_is_prepared_and_the_reason_given(
    tmp_path: Path, work: Path
) -> None:
    result, calls, output = push_step(
        tmp_path, work, "wait", EVENT="workflow_dispatch", VERSION="1.0.0"
    )

    assert result.returncode == 0, result.stderr
    assert calls == ["uv run --no-sync python .github/scripts/prepare_release.py 1.0.0"]
    assert "It waits for you, as it was prepared by hand." in output["body"]


@pytest.mark.parametrize(("answer", "fails"), [("release", "yes"), ("", ""), ("releases", "")])
def test_nothing_is_pushed_when_there_is_no_release_to_push(
    tmp_path: Path, work: Path, answer: str, fails: str
) -> None:
    result, _, output = push_step(tmp_path, work, answer, FAILS=fails)

    assert result.returncode != 0
    assert git(work, "ls-remote", "origin", "refs/heads/release/*") == ""
    assert output == {}


BODY = "This $(merges) `by itself`.\n\n- One."
CREATE = "pr create --base main --head release/0.2.0 --title chore: release 0.2.0 --body-file"


def open_step(
    tmp_path: Path, answer: str, gh: str = ""
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    return step(
        tmp_path,
        PREPARE,
        "open",
        OPEN,
        {"gh": gh or f'if [ "$1 $2" = "pr create" ]; then echo {URL}; fi'},
        ANSWER=answer,
        VERSION="0.2.0",
        TITLE="chore: release 0.2.0",
        BODY=BODY,
        HEAD_SHA="abc123",
        RUNNER_TEMP=str(tmp_path),
    )


@pytest.mark.parametrize("answer", ["release", "level"])
def test_what_no_person_has_to_read_is_set_to_merge(tmp_path: Path, answer: str) -> None:
    result, calls = open_step(tmp_path, answer)

    assert result.returncode == 0, result.stderr
    assert calls == [
        f"{CREATE} {tmp_path}/body.md",
        f"pr merge {URL} --auto --merge --match-head-commit abc123",
    ]
    assert (tmp_path / "body.md").read_text() == BODY + "\n"


@pytest.mark.parametrize("answer", ["wait", "", "nothing"])
def test_anything_else_is_only_opened(tmp_path: Path, answer: str) -> None:
    result, calls = open_step(tmp_path, answer)

    assert result.returncode == 0, result.stderr
    assert calls == [f"{CREATE} {tmp_path}/body.md"]


def test_a_pull_request_that_was_not_opened_is_not_merged(tmp_path: Path) -> None:
    result, calls = open_step(tmp_path, "release", gh="exit 1")

    assert result.returncode != 0
    assert len(calls) == 1


def first_step(job: str) -> list[str]:
    """The lines of a job's first step, without its comments."""
    text = re.split(r"^ {6}- ", job, flags=re.MULTILINE)[1]
    return [line.strip() for line in text.splitlines() if not line.strip().startswith("#")]


def test_only_the_job_that_opens_it_has_the_key_and_it_runs_nothing_of_ours() -> None:
    opening = jobs(PREPARE)["open"]
    merging = jobs("dependency-updates.yml")["merge"]

    assert actions(opening) == ["actions/create-github-app-token"]
    assert "python" not in opening
    assert ".github" not in opening
    assert "\n    permissions: {}\n" in opening
    assert "\n      name: automation\n" in opening
    assert first_step(opening) == first_step(merging)
    assert "environment:" not in jobs(PREPARE)["prepare"]
    assert "secrets." not in jobs(PREPARE)["prepare"]


def test_nothing_is_opened_when_there_is_nothing_to_do() -> None:
    assert (
        "\n    needs: prepare\n    if: needs.prepare.outputs.answer != 'nothing'\n"
        in (jobs(PREPARE)["open"])
    )
    assert "\n        if: steps.decide.outputs.answer != 'nothing'\n" in jobs(PREPARE)["prepare"]


def test_opening_that_hangs_fails_before_its_job_is_cancelled() -> None:
    """A failed run says so, and a cancelled one does not."""
    head_, steps = jobs(PREPARE)["open"].split("\n    steps:\n")
    limit = re.search(r"^ {4}timeout-minutes: (\d+)$", head_, re.MULTILINE)
    own = re.search(rf"- name: {OPEN}\n(?: {{8}}.*\n)*? {{8}}timeout-minutes: (\d+)\n", steps)

    assert limit and own
    assert int(own[1]) < int(limit[1])


def test_it_runs_once_a_day() -> None:
    text = (WORKFLOWS / PREPARE).read_text(encoding="utf-8")

    assert '\n  schedule:\n    - cron: "41 6 * * *"\n' in text


def test_develop_is_also_brought_level_when_nothing_was_new() -> None:
    """ "release" is then skipped, which must not skip this job; nor may it run after a failure."""
    assert "\n    needs: [check, release]\n" in jobs("publish.yml")["develop"]
    assert (
        "\n    if: ${{ !cancelled() && (needs.release.result == 'success' "
        "|| needs.check.outputs.new == 'false') }}\n"
    ) in jobs("publish.yml")["develop"]


@pytest.mark.parametrize(
    ("new", "level", "opens"),
    [("false", 0, False), ("false", 1, False), ("true", 0, False), ("true", 1, True)],
)
def test_a_pull_request_brings_back_only_what_was_released(
    tmp_path: Path, new: str, level: int, opens: bool
) -> None:
    script = tmp_path / ".github" / "scripts" / "level-develop.sh"
    script.parent.mkdir(parents=True)
    script.write_text(f"exit {level}\n")

    result, calls = step(
        tmp_path,
        "publish.yml",
        "develop",
        LEVEL,
        {"gh": 'if [ "$2" = list ]; then echo 0; fi'},
        cwd=tmp_path,
        NEW=new,
        VERSION="0.2.0",
        GITHUB_SHA="abc123",
        GH_REPO="owner/repo",
    )

    assert result.returncode == 0, result.stderr
    assert any(call.startswith("pr create --base develop") for call in calls) == opens
    if not opens:
        assert calls == []


def test_nothing_that_updates_itself_unread_runs_in_the_job_that_may_push() -> None:
    """The decision is made before anything is installed, and then only git-cliff is."""
    prepare = jobs(PREPARE)["prepare"]

    assert prepare.index(f"name: {DECIDE}") < prepare.index("astral-sh/setup-uv@")
    assert "uv " not in script(PREPARE, "prepare", DECIDE)
    assert re.findall(r"^ +(?:- )?run: (uv .*)$", prepare, re.MULTILINE) == [
        "uv sync --locked --only-group release"
    ]
    assert re.findall(r"uv run (\S+)", script(PREPARE, "prepare", PUSH)) == ["--no-sync"]


def test_a_release_is_prepared_with_git_cliff_alone() -> None:
    pyproject = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    groups = pyproject["dependency-groups"]

    assert [requirement.partition("==")[0] for requirement in groups["release"]] == ["git-cliff"]
    assert {"include-group": "release"} in groups["dev"]


@pytest.mark.parametrize(
    "path", sorted((ROOT / ".github" / "scripts").glob("*.py")), ids=lambda path: path.name
)
def test_the_scripts_are_written_for_the_runners_own_python(path: Path) -> None:
    """ubuntu-24.04 has Python 3.12, and the project's own is newer."""
    ast.parse(path.read_text(encoding="utf-8"), feature_version=(3, 12))
