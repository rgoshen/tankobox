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
PUSH = "Describe the release's pull request, and send its commit"
OPEN = "Open it, and let it merge if no person has to read it"
LEVEL = "Move develop to the release, or open a pull request if it has newer work"
TAG = "Tag it, unless it is tagged"
RELEASE = "Publish the release of that tag"
# So that nothing set up on this machine changes what Git does.
NO_GIT_CONFIG = {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"}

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


# Stands in for GitHub's API: it makes what it is sent in the origin, on no branch.
GITHUB = r"""
origin=$(git remote get-url origin)
export GIT_AUTHOR_NAME=bot GIT_AUTHOR_EMAIL=bot@example.com
export GIT_COMMITTER_NAME=bot GIT_COMMITTER_EMAIL=bot@example.com
case "$2" in
  */git/"$BREAKS") exit 1 ;;
  */git/blobs) jq -r .content | base64 -d | git -C "$origin" hash-object -w --stdin ;;
  */git/trees)
    cat > "$RUNNER_TEMP/tree.json"
    export GIT_INDEX_FILE="$RUNNER_TEMP/index"
    git -C "$origin" read-tree "$(jq -r .base_tree "$RUNNER_TEMP/tree.json")"
    jq -r '.tree[] | "\(.mode),\(.sha),\(.path)"' "$RUNNER_TEMP/tree.json" |
      while read -r entry; do git -C "$origin" update-index --add --cacheinfo "$entry"; done
    if [ -n "$WRONG_TREE" ]; then echo "$WRONG_TREE"; else git -C "$origin" write-tree; fi
    ;;
  */git/commits)
    cat > "$RUNNER_TEMP/commit.json"
    git -C "$origin" commit-tree "$(jq -r .tree "$RUNNER_TEMP/commit.json")" \
      -p "$(jq -r '.parents[0]' "$RUNNER_TEMP/commit.json")" \
      -m "$(jq -r .message "$RUNNER_TEMP/commit.json")"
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
        {"uv": PREPARING, "gh": GITHUB},
        cwd=work,
        ANSWER=answer,
        GITHUB_OUTPUT=str(output),
        RUNNER_TEMP=str(tmp_path),
        **NO_GIT_CONFIG,
        **{
            "EVENT": "schedule",
            "VERSION": "",
            "FAILS": "",
            "WRONG_TREE": "",
            "BREAKS": "",
            **environment,
        },
        GH_REPO="rgoshen/tankobox",
    )
    return result, calls, outputs(output)


def pushed(work: Path, branch: str) -> str:
    return git(work, "ls-remote", "origin", f"refs/heads/{branch}").split("\t")[0]


def head(work: Path) -> str:
    return git(work, "rev-parse", "HEAD").strip()


SEND = "api repos/rgoshen/tankobox/git/{} --input - --jq .sha"


def on_github(work: Path, *arguments: str) -> str:
    return git(Path(git(work, "remote", "get-url", "origin").strip()), *arguments).strip()


def test_bringing_main_level_takes_develop_as_it_is(tmp_path: Path, work: Path) -> None:
    before = head(work)

    result, calls, output = push_step(tmp_path, work, "level")

    assert result.returncode == 0, result.stderr
    assert head(work) == before
    assert calls == ["uv version --short"]
    assert git(work, "ls-remote", "origin", "refs/heads/release/*") == ""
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
        ("wait", "Merging this releases 0.2.0", "It waits for you, as there is more than updates"),
    ],
)
def test_a_release_is_committed_and_described(
    tmp_path: Path, work: Path, answer: str, starts: str, says: str
) -> None:
    before = head(work)

    result, calls, output = push_step(tmp_path, work, answer)

    assert result.returncode == 0, result.stderr
    assert calls[1:] == [SEND.format("blobs"), SEND.format("trees"), SEND.format("commits")]
    assert git(work, "ls-remote", "origin", "refs/heads/release/*") == ""
    sent = on_github(work, "log", "--format=%s %P %T", "-1", output["sha"])
    tree = git(work, "rev-parse", "HEAD^{tree}").strip()
    assert sent == f"chore: release 0.2.0 {before} {tree}"
    assert output["version"] == "0.2.0"
    assert output["title"] == "chore: release 0.2.0"
    assert output["body"].startswith(starts)
    assert says in output["body"]
    assert "- Show $(more)." in output["body"]
    assert "First." not in output["body"]
    assert "Approve workflows" not in output["body"]
    assert ("waits for you" in output["body"]) == (answer == "wait")


@pytest.mark.parametrize(
    "reason",
    [
        "an update that someone changed",
        "a fix that only `main` has, which the changelog below does not list either",
    ],
)
def test_it_says_everything_it_may_be_waiting_for(tmp_path: Path, work: Path, reason: str) -> None:
    result, _, output = push_step(tmp_path, work, "wait")

    assert result.returncode == 0, result.stderr
    assert reason in output["body"]


def test_by_hand_the_chosen_version_is_prepared_and_the_reason_given(
    tmp_path: Path, work: Path
) -> None:
    result, calls, output = push_step(
        tmp_path, work, "wait", EVENT="workflow_dispatch", VERSION="1.0.0"
    )

    assert result.returncode == 0, result.stderr
    assert calls[0] == "uv run --no-sync python .github/scripts/prepare_release.py 1.0.0"
    assert "It waits for you, as it was prepared by hand." in output["body"]


@pytest.mark.parametrize(("answer", "fails"), [("release", "yes"), ("", ""), ("releases", "")])
def test_nothing_is_pushed_when_there_is_no_release_to_push(
    tmp_path: Path, work: Path, answer: str, fails: str
) -> None:
    result, _, output = push_step(tmp_path, work, answer, FAILS=fails)

    assert result.returncode != 0
    assert git(work, "ls-remote", "origin", "refs/heads/release/*") == ""
    assert output == {}


def test_a_commit_that_github_would_make_differently_fails(tmp_path: Path, work: Path) -> None:
    result, calls, output = push_step(tmp_path, work, "release", WRONG_TREE="0" * 40)

    assert result.returncode != 0
    assert SEND.format("commits") not in calls
    assert output == {}


@pytest.mark.parametrize("call", ["blobs", "trees", "commits"])
def test_a_commit_that_can_not_be_sent_fails(tmp_path: Path, work: Path, call: str) -> None:
    result, _, output = push_step(tmp_path, work, "release", BREAKS=call)

    assert result.returncode != 0
    assert output == {}


BODY = "This $(merges) `by itself`.\n\n- One."
CREATE = "pr create --base main --head release/0.2.0 --title chore: release 0.2.0 --body-file"
BRANCH = "api repos/rgoshen/tankobox/git/refs -f ref=refs/heads/release/0.2.0 -f sha=abc123"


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
        GH_REPO="rgoshen/tankobox",
        RUNNER_TEMP=str(tmp_path),
    )


@pytest.mark.parametrize("answer", ["release", "level"])
def test_what_no_person_has_to_read_is_set_to_merge(tmp_path: Path, answer: str) -> None:
    result, calls = open_step(tmp_path, answer)

    assert result.returncode == 0, result.stderr
    assert calls == [
        BRANCH,
        f"{CREATE} {tmp_path}/body.md",
        f"pr merge {URL} --auto --merge --match-head-commit abc123",
    ]
    assert (tmp_path / "body.md").read_text() == BODY + "\n"


@pytest.mark.parametrize("answer", ["wait", "", "nothing"])
def test_anything_else_is_only_opened(tmp_path: Path, answer: str) -> None:
    result, calls = open_step(tmp_path, answer)

    assert result.returncode == 0, result.stderr
    assert calls == [BRANCH, f"{CREATE} {tmp_path}/body.md"]


def test_a_pull_request_that_was_not_opened_is_not_merged(tmp_path: Path) -> None:
    result, calls = open_step(tmp_path, "release", gh='if [ "$1" = pr ]; then exit 1; fi')

    assert result.returncode != 0
    assert calls == [BRANCH, f"{CREATE} {tmp_path}/body.md"]


LOOK = "api repos/rgoshen/tankobox/git/ref/heads/release/0.2.0 --jq .object.sha"
THERE = 'case "$*" in *git/refs*) exit 1 ;; *git/ref/heads/*) echo "$SHA_THERE" ;; esac'


def test_a_branch_that_can_not_be_made_gets_no_pull_request(tmp_path: Path) -> None:
    result, calls = open_step(tmp_path, "release", gh="exit 1")

    assert result.returncode != 0
    assert calls == [BRANCH, LOOK]


@pytest.mark.parametrize(("sha", "goes_on"), [("abc123", True), ("def456", False)])
def test_a_branch_that_is_there_is_used_only_if_it_is_this_release(
    tmp_path: Path, sha: str, goes_on: bool
) -> None:
    """As when the job is run again after the branch was made."""
    gh = f'SHA_THERE={sha}; {THERE}; if [ "$1" = pr ]; then echo {URL}; fi'

    result, calls = open_step(tmp_path, "wait", gh=gh)

    assert (result.returncode == 0) == goes_on, result.stderr
    assert calls == [BRANCH, LOOK] + ([f"{CREATE} {tmp_path}/body.md"] if goes_on else [])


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


def level_step(
    tmp_path: Path, work: Path, new: str, level: int
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    """With a level-develop.sh that ends with `level`."""
    script = work / ".github" / "scripts" / "level-develop.sh"
    script.parent.mkdir(parents=True)
    script.write_text(f"exit {level}\n")
    return step(
        tmp_path,
        "publish.yml",
        "develop",
        LEVEL,
        {"gh": 'if [ "$2" = list ]; then echo 0; fi'},
        cwd=work,
        NEW=new,
        VERSION="0.2.0",
        GITHUB_SHA=head(work),
        **NO_GIT_CONFIG,
    )


MERGE_BRANCH = "bugfix/merge-0.2.0"
ASKS_FOR_ONE = f"pr list --head {MERGE_BRANCH} --state all --json number --jq length"
OPENS_ONE = f"pr create --base develop --head {MERGE_BRANCH} --title "


@pytest.mark.parametrize(
    ("new", "level", "opens"),
    [("false", 0, False), ("false", 1, False), ("true", 0, False), ("true", 1, True)],
)
def test_a_pull_request_brings_back_only_what_was_released(
    tmp_path: Path, work: Path, new: str, level: int, opens: bool
) -> None:
    result, calls = level_step(tmp_path, work, new, level)

    assert result.returncode == 0, result.stderr
    if opens:
        assert pushed(work, MERGE_BRANCH) == head(work)
        assert calls[0] == ASKS_FOR_ONE
        assert calls[1].startswith(OPENS_ONE)
    else:
        assert pushed(work, MERGE_BRANCH) == ""
        assert calls == []


def test_a_merge_branch_that_is_there_is_left_as_it_is(tmp_path: Path, work: Path) -> None:
    """A person may have put the fix of a conflict on it."""
    git(work, "push", "-q", "origin", f"develop:{MERGE_BRANCH}")
    there = head(work)
    git(work, "commit", "-q", "--allow-empty", "-m", "chore: release 0.2.0")

    result, calls = level_step(tmp_path, work, "true", 1)

    assert result.returncode == 0, result.stderr
    assert pushed(work, MERGE_BRANCH) == there
    assert calls[1].startswith(OPENS_ONE)


@pytest.fixture
def released(tmp_path: Path, work: Path) -> Path:
    """The release commit as "Publish release" checks it out: that commit alone."""
    git(work, "commit", "-q", "--allow-empty", "-m", "chore: release 0.2.0")
    git(work, "push", "-q", "origin", "develop")
    folder = tmp_path / "released"
    origin = (tmp_path / "origin.git").as_uri()
    git(tmp_path, "clone", "-q", "--depth", "1", "--branch", "develop", origin, str(folder))
    assert git(folder, "rev-parse", "--is-shallow-repository") == "true\n"
    return folder


def tagged(work: Path) -> str:
    return git(work, "ls-remote", "origin", "refs/tags/v0.2.0").split("\t")[0]


def tag_step(tmp_path: Path, released: Path) -> subprocess.CompletedProcess[str]:
    result, _ = step(
        tmp_path,
        "publish.yml",
        "release",
        TAG,
        {},
        cwd=released,
        VERSION="0.2.0",
        GITHUB_SHA=head(released),
        **NO_GIT_CONFIG,
    )
    return result


def test_the_release_commit_is_tagged(tmp_path: Path, work: Path, released: Path) -> None:
    result = tag_step(tmp_path, released)

    assert result.returncode == 0, result.stderr
    assert tagged(work) == head(released)


@pytest.mark.parametrize("newer", [False, True], ids=["run again", "at another commit"])
def test_a_tag_that_is_there_is_never_moved(
    tmp_path: Path, work: Path, released: Path, newer: bool
) -> None:
    git(work, "push", "-q", "origin", "develop:refs/tags/v0.2.0")
    there = head(work)
    if newer:
        git(released, "commit", "-q", "--allow-empty", "-m", "chore: later")

    result = tag_step(tmp_path, released)

    assert result.returncode == 0, result.stderr
    assert tagged(work) == there


def test_a_tag_that_is_refused_fails_the_job(tmp_path: Path, work: Path, released: Path) -> None:
    hook = tmp_path / "origin.git" / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)

    result = tag_step(tmp_path, released)

    assert result.returncode != 0
    assert tagged(work) == ""


@pytest.mark.parametrize(("view", "creates"), [("exit 1", True), ("exit 0", False)])
def test_the_release_is_of_the_tag_that_is_there(tmp_path: Path, view: str, creates: bool) -> None:
    (tmp_path / "CHANGELOG.md").write_text("## [0.2.0]\n\n- New.\n\n## [0.1.0]\n\nFirst.\n")

    result, calls = step(
        tmp_path,
        "publish.yml",
        "release",
        RELEASE,
        {"gh": f'if [ "$2" = view ]; then {view}; fi'},
        cwd=tmp_path,
        VERSION="0.2.0",
        RUNNER_TEMP=str(tmp_path),
    )

    assert result.returncode == 0, result.stderr
    create = f"release create v0.2.0 --verify-tag --title 0.2.0 --notes-file {tmp_path}/notes.md"
    assert calls == ["release view v0.2.0", *([create] if creates else [])]


def test_a_release_that_is_missing_is_made_when_run_again() -> None:
    """A full rerun skips "publish" once tagged; after a failed one the job must not run."""
    assert "\n    needs: [check, publish]\n" in jobs("publish.yml")["release"]
    assert (
        "\n    if: ${{ !cancelled() && (needs.publish.result == 'success' "
        "|| needs.check.outputs.new == 'false') }}\n"
    ) in jobs("publish.yml")["release"]


def test_the_release_job_tags_with_the_deploy_key_before_it_publishes() -> None:
    """The built-in token may not make a ref where the workflows are not the default branch's."""
    release = jobs("publish.yml")["release"]

    assert "\n    environment:\n      name: develop\n      deployment: false\n" in release
    assert first_step(release)[1:] == ["with:", "ssh-key: ${{ secrets.DEVELOP_DEPLOY_KEY }}"]
    assert release.index(TAG) < release.index(RELEASE)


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
