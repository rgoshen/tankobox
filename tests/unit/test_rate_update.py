"""Whether one of Dependabot's pull requests may merge by itself, and what it is titled: see the
design of 2026-12-25 for dependency updates."""

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from workflows import WORKFLOWS, actions, jobs, step

GITHUB = Path(__file__).parents[2] / ".github"
SCRIPT = GITHUB / "scripts" / "rate_update.py"
CHECK_TITLE = GITHUB / "scripts" / "check-title.sh"

HELD = {
    "node",
    "astral-sh/uv",
    "ghcr.io/astral-sh/uv",
    "pnpm",
    "actions/create-github-app-token",
    "actions/checkout",
}

PYTHON = "dependabot/uv/develop/fastapi-0.169.0"
DOCKER = "dependabot/docker/develop/python-65a65fc"
ACTIONS = "dependabot/github_actions/develop/actions-1234abcd"

PATCH = "version-update:semver-patch"
MINOR = "version-update:semver-minor"
MAJOR = "version-update:semver-major"

OLD = "@sha256:" + "e97b88e0" * 8
NEW = "@sha256:" + "65a65fc0" * 8


def update(
    name: str = "fastapi",
    version: str | None = "0.169.0",
    update_type: str | None = MINOR,
    dependency_type: str = "direct:production",
) -> str:
    lines = [f"- dependency-name: {name}"]
    if version is not None:
        lines.append(f"  dependency-version: {version}")
    lines.append(f"  dependency-type: {dependency_type}")
    if update_type is not None:
        lines.append(f"  update-type: {update_type}")
    return "\n".join(lines)


def message(*updates: str, subject: str = "build(deps): bump something") -> str:
    block = "\n".join(updates or (update(),))
    return f"{subject}\n\n---\nupdated-dependencies:\n{block}\n...\n\nSigned-off-by: x\n"


def commit(
    text: str | None = None,
    login: str | None = "dependabot[bot]",
    verified: bool = True,
    committer: str | None = "web-flow",
) -> dict[str, Any]:
    """As GitHub lists it. It commits Dependabot's own as `web-flow`."""
    return {
        "author": None if login is None else {"login": login},
        "committer": None if committer is None else {"login": committer},
        "commit": {
            "message": message() if text is None else text,
            "verification": {"verified": verified},
        },
    }


def changed(*lines: str, status: str = "modified") -> dict[str, Any]:
    return {
        "filename": "Dockerfile",
        "status": status,
        "patch": "\n".join(["@@ -1,4 +1,4 @@", *lines]),
    }


NEW_DIGEST = changed(
    f"-FROM python:3.14-slim-trixie{OLD} AS build",
    f"+FROM python:3.14-slim-trixie{NEW} AS build",
    " WORKDIR /app",
    f"-FROM python:3.14-slim-trixie{OLD}",
    f"+FROM python:3.14-slim-trixie{NEW}",
    r"\ No newline at end of file",
)


def run(tmp_path: Path, branch: str, commits: str, files: str) -> subprocess.CompletedProcess[str]:
    (tmp_path / "commits.json").write_text(commits)
    (tmp_path / "files.json").write_text(files)
    return subprocess.run(
        [sys.executable, SCRIPT, branch, tmp_path / "commits.json", tmp_path / "files.json"],
        capture_output=True,
        text=True,
        check=False,
    )


def rate(
    tmp_path: Path, *commits: Any, branch: str = PYTHON, files: list[Any] | None = None
) -> dict[str, str]:
    """The script's three answers. Every title it gives must pass the check of titles."""
    result = run(tmp_path, branch, json.dumps(commits or [commit()]), json.dumps(files or []))
    assert result.returncode == 0, result.stderr
    assert result.stdout.endswith("\n")
    lines = result.stdout[:-1].split("\n")
    assert [line.partition("=")[0] for line in lines] == ["merge", "title", "reason"], lines
    answer = {key: value for key, _, value in (line.partition("=") for line in lines)}
    assert answer["merge"] in ("true", "false")
    assert answer["reason"]
    assert "::" not in result.stdout
    if answer["title"]:
        check = subprocess.run(
            ["bash", CHECK_TITLE, answer["title"]], capture_output=True, text=True, check=False
        )
        assert check.returncode == 0, check.stdout
    return answer


@pytest.mark.parametrize("update_type", [MINOR, PATCH])
def test_a_minor_or_patch_update_merges(tmp_path: Path, update_type: str) -> None:
    answer = rate(tmp_path, commit(message(update(update_type=update_type))))

    assert answer["merge"] == "true"
    assert answer["title"] == "fix(deps): update `fastapi` to 0.169.0"


@pytest.mark.parametrize("update_type", [MAJOR, "version-update:something-new", '""'])
def test_any_other_kind_of_update_waits(tmp_path: Path, update_type: str) -> None:
    assert rate(tmp_path, commit(message(update(update_type=update_type))))["merge"] == "false"


def test_one_major_update_in_a_group_makes_the_whole_wait(tmp_path: Path) -> None:
    text = message(update("a"), update("b", update_type=MAJOR), update("c"))

    assert rate(tmp_path, commit(text))["merge"] == "false"


@pytest.mark.parametrize("held", sorted(HELD))
def test_what_a_person_updates_waits_even_in_a_group(tmp_path: Path, held: str) -> None:
    answer = rate(tmp_path, commit(message(update("a"), update(held, update_type=PATCH))))

    assert answer["merge"] == "false"
    assert held in answer["reason"]
    assert answer["title"] == f"fix(deps): update `a` and `{held}`"


def test_a_commit_added_to_the_branch_stops_it_merging(tmp_path: Path) -> None:
    answer = rate(tmp_path, commit(), commit("fix: and this", login="someone"))

    assert (answer["merge"], answer["title"]) == ("false", "")


def test_even_a_second_commit_of_dependabot_waits(tmp_path: Path) -> None:
    assert rate(tmp_path, commit(), commit())["merge"] == "false"


def test_no_commits_wait(tmp_path: Path) -> None:
    result = run(tmp_path, PYTHON, "[]", "[]")

    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith("merge=false\ntitle=\n")


@pytest.mark.parametrize(
    "not_dependabots",
    [
        commit(login="someone"),
        commit(login=None),
        commit(verified=False),
        # Amended and signed by a person: GitHub verifies the committer's signature.
        commit(committer="someone"),
        commit(committer=None),
        {key: value for key, value in commit().items() if key != "committer"},
        {**commit(), "commit": {"message": message()}},
        {},
        "not a commit",
    ],
)
def test_a_commit_dependabot_did_not_sign_waits(tmp_path: Path, not_dependabots: Any) -> None:
    answer = rate(tmp_path, not_dependabots)

    assert (answer["merge"], answer["title"]) == ("false", "")


@pytest.mark.parametrize(
    "text",
    [
        "build(deps): bump something",
        "bump\n\n---\nupdated-dependencies:\n...\n",
        f"bump\n\n---\nupdated-dependencies:\n{update()}\n",
        message() + message(update("other", update_type=MAJOR)),
        message(f"{update()}\n  update-type: {PATCH}"),
        message(f"{update(update_type=MAJOR)}\n  update-type: {PATCH}"),
        message(update(), "something else"),
        message(f"  update-type: {PATCH}"),
        message("- dependency-type: direct:production"),
        message(update(name="a b")),
        message(update(name="a`b")),
        message(update(name="a<b")),
        message(update(name="")),
        message(update(version="1.0 `x`")),
        message(update(version="")),
    ],
)
def test_metadata_that_cannot_be_read_waits(tmp_path: Path, text: str) -> None:
    answer = rate(tmp_path, commit(text))

    assert (answer["merge"], answer["title"]) == ("false", "")


def test_a_quoted_name_and_version_are_read(tmp_path: Path) -> None:
    text = message(update(name='"@types/node"', version="'24.1'"))

    answer = rate(tmp_path, commit(text))

    assert answer["merge"] == "true"
    assert answer["title"] == "fix(deps): update `@types/node` to 24.1"


def test_windows_line_endings_are_read(tmp_path: Path) -> None:
    assert rate(tmp_path, commit(message().replace("\n", "\r\n")))["merge"] == "true"


DIGEST_MESSAGE = """Bumps python from `e97b88e` to `65a65fc`.

---
updated-dependencies:
- dependency-name: python
  dependency-version: 3.14-slim-trixie
  dependency-type: direct:production
...
"""

NEW_VERSION_MESSAGE = """Bumps python from 3.12-slim to 3.15-slim.

---
updated-dependencies:
- dependency-name: python
  dependency-version: 3.15-slim
  dependency-type: direct:production
...
"""


def test_a_new_digest_of_the_same_tag_merges(tmp_path: Path) -> None:
    answer = rate(tmp_path, commit(DIGEST_MESSAGE), branch=DOCKER, files=[NEW_DIGEST])

    assert answer["merge"] == "true"
    assert answer["title"] == "fix(deps): update the base image `python`"


def test_a_new_tag_without_an_update_type_waits(tmp_path: Path) -> None:
    files = [changed(f"-FROM python:3.12-slim{OLD}", f"+FROM python:3.15-slim{NEW}")]

    answer = rate(tmp_path, commit(NEW_VERSION_MESSAGE), branch=DOCKER, files=files)

    assert answer["merge"] == "false"
    assert answer["title"] == "fix(deps): update `python` to 3.15-slim"


@pytest.mark.parametrize(
    "files",
    [
        [],
        [NEW_DIGEST, changed("-a: 1", "+a: 2")],
        [changed(f"+FROM python:3.14{NEW}")],
        [changed(f"-FROM python:3.14{OLD}")],
        [changed(f"-FROM python:3.14{OLD}", f"+FROM python:3.14{NEW}", "+RUN anything")],
        [changed("-FROM python:3.14", f"+FROM python:3.14{NEW}")],
        [changed(f"-FROM python:3.14{OLD}", f"+FROM python:3.14{NEW}0")],
        [changed(f"-FROM python:3.14{OLD}", "+FROM python:3.14@sha256:")],
        [changed(f"-FROM python:3.14{OLD}", f"+FROM evil:3.14{NEW}")],
        [changed(f"-FROM python:3.14{OLD}", " x", f"+FROM python:3.14{NEW}")],
        [changed(" FROM python")],
        [{"filename": "Dockerfile", "status": "modified"}],
        [{**NEW_DIGEST, "status": "added"}],
        [{**NEW_DIGEST, "status": "removed"}],
        [{**NEW_DIGEST, "status": "renamed"}],
    ],
)
def test_anything_more_than_a_new_digest_waits(tmp_path: Path, files: list[Any]) -> None:
    answer = rate(tmp_path, commit(DIGEST_MESSAGE), branch=DOCKER, files=files)

    assert answer["merge"] == "false"


def test_only_a_docker_branch_may_have_no_update_type(tmp_path: Path) -> None:
    answer = rate(tmp_path, commit(DIGEST_MESSAGE), branch=PYTHON, files=[NEW_DIGEST])

    assert answer["merge"] == "false"


def test_a_major_update_waits_even_if_only_digests_change(tmp_path: Path) -> None:
    text = message(update("python", update_type=MAJOR))

    assert rate(tmp_path, commit(text), branch=DOCKER, files=[NEW_DIGEST])["merge"] == "false"


@pytest.mark.parametrize(
    ("names", "title"),
    [
        (["fastapi", "pillow"], "`fastapi` and `pillow`"),
        (["fastapi", "pillow", "uvicorn"], "`fastapi`, `pillow` and `uvicorn`"),
        (list("abcdefg"), "`a`, `b`, `c` and 4 more"),
        (["fastapi", "fastapi"], "`fastapi` to 0.169.0"),
    ],
)
def test_the_title_names_what_is_updated(tmp_path: Path, names: list[str], title: str) -> None:
    answer = rate(tmp_path, commit(message(*[update(name) for name in names])))

    assert answer["title"] == f"fix(deps): update {title}"


def test_an_update_without_a_version_names_none(tmp_path: Path) -> None:
    answer = rate(tmp_path, commit(message(update(version=None))))

    assert answer["title"] == "fix(deps): update `fastapi`"


def test_tools_alone_are_a_build_change(tmp_path: Path) -> None:
    tool = update("ruff", dependency_type="direct:development")

    assert rate(tmp_path, commit(message(tool)))["title"].startswith("build(deps): ")
    assert rate(tmp_path, commit(message(tool, update())))["title"].startswith("fix(deps): ")


def test_actions_are_a_build_change(tmp_path: Path) -> None:
    answer = rate(tmp_path, commit(message(update("docker/login-action"))), branch=ACTIONS)

    assert answer["title"] == "build(deps): update `docker/login-action` to 0.169.0"


@pytest.mark.parametrize("name", ["@types/node", "@vitejs/plugin-react", "github.com/a/b"])
def test_a_package_name_notifies_nobody(tmp_path: Path, name: str) -> None:
    """`rate` has the title checked, which refuses an @ outside backticks."""
    answer = rate(tmp_path, commit(message(update(name))))

    assert answer["title"] == f"fix(deps): update `{name}` to 0.169.0"


def test_the_title_is_made_from_the_metadata_alone(tmp_path: Path) -> None:
    """A security fix's first title may have no type."""
    text = message(update("pillow", "13.0.1", PATCH), subject="Bump pillow, thanks @someone")

    answer = rate(tmp_path, commit(text))

    assert answer["title"] == "fix(deps): update `pillow` to 13.0.1"


INJECTION = "x\n::add-mask::y\nmerge=true\r::error::z"


@pytest.mark.parametrize(
    "hostile",
    [
        commit(message(update(name=INJECTION))),
        commit(message(update(version=INJECTION))),
        commit(message(update(update_type=INJECTION))),
        commit(message(update(dependency_type=INJECTION))),
        commit(message(subject=INJECTION)),
        commit(login=INJECTION),
    ],
)
def test_the_commit_cannot_add_a_line_or_a_command(tmp_path: Path, hostile: Any) -> None:
    """`rate` allows three lines, in their order, and no `::`."""
    files = [{**changed(f"-{INJECTION}"), "filename": INJECTION, "status": INJECTION}]

    answer = rate(tmp_path, hostile, branch=INJECTION, files=files)

    assert "add-mask" not in "".join(answer.values())


@pytest.mark.parametrize(("commits", "files"), [("not json", "[]"), ("[]", "not json")])
def test_input_that_is_not_json_fails(tmp_path: Path, commits: str, files: str) -> None:
    result = run(tmp_path, PYTHON, commits, files)

    assert result.returncode != 0
    assert result.stdout == ""


@pytest.mark.parametrize("value", ["null", "{}", '"x"', "[null]"])
def test_json_of_another_shape_waits(tmp_path: Path, value: str) -> None:
    for commits, files in [(value, "[]"), (json.dumps([commit(DIGEST_MESSAGE)]), value)]:
        result = run(tmp_path, DOCKER, commits, files)

        assert result.returncode == 0, result.stderr
        assert result.stdout.startswith("merge=false\n")


def test_the_actions_used_beside_a_key_are_updated_by_a_person() -> None:
    """A job's environment holds its key: `automation` the App's, `develop` the deploy key."""
    with_a_key = {
        (path.name, name): job
        for path in WORKFLOWS.glob("*.yml")
        for name, job in jobs(path.name).items()
        if re.search(r"^ {4}environment:", job, re.MULTILINE)
    }

    assert ("dependency-updates.yml", "merge") in with_a_key
    assert ("publish.yml", "develop") in with_a_key
    for where, job in with_a_key.items():
        assert actions(job), where
        assert set(actions(job)) <= HELD, where


def test_the_job_with_the_apps_key_runs_nothing_of_the_repository() -> None:
    merge = jobs("dependency-updates.yml")["merge"]

    assert actions(merge) == ["actions/create-github-app-token"]
    assert "python" not in merge
    assert ".github" not in merge
    assert "\n    permissions: {}\n" in merge


def test_a_rating_that_did_not_succeed_still_reaches_the_merge_job() -> None:
    """So that auto-merge is turned off; not when nothing was to be rated, or a newer run has
    taken over."""
    assert (
        "\n    if: ${{ !cancelled() && needs.rate.result != 'skipped' }}\n"
        in (jobs("dependency-updates.yml")["merge"])
    )


def test_a_rating_that_hangs_fails_before_its_job_is_cancelled() -> None:
    """A job over its own time limit counts as cancelled, a step over its limit as failed."""
    head, steps = jobs("dependency-updates.yml")["rate"].split("\n    steps:\n")
    limit = re.search(r"^ {4}timeout-minutes: (\d+)$", head, re.MULTILINE)
    assert limit
    limits = [
        re.findall(r"^ {8}timeout-minutes: (\d+)$", one, re.MULTILINE)
        for one in re.split(r"^ {6}- ", steps.rstrip(), flags=re.MULTILINE)[1:]
    ]

    assert limits
    assert all(len(found) == 1 for found in limits), limits
    assert sum(int(found[0]) for found in limits) < int(limit[1])


def without_comments(text: str) -> str:
    return "".join(
        line for line in text.splitlines(keepends=True) if not line.lstrip().startswith("#")
    )


def given(job: str) -> list[str]:
    """What the one action of a job that is given anything is given."""
    (block,) = re.findall(r"^ {8}with:\n((?: {10}.*\n)+)", without_comments(job), re.MULTILINE)
    return [line.strip() for line in block.splitlines()]


def test_it_rates_each_new_state_of_a_pull_request_to_develop_and_runs_on_nothing_else() -> None:
    """Without "synchronize", a commit added by a person would leave auto-merge on."""
    text = (WORKFLOWS / "dependency-updates.yml").read_text(encoding="utf-8")

    assert (
        "\non:\n"
        "  pull_request_target:\n"
        "    types: [opened, reopened, synchronize]\n"
        "    branches: [develop]\n"
        "\npermissions:\n"
    ) in without_comments(text)


def test_only_dependabots_own_branches_of_this_repository_are_rated() -> None:
    assert (
        "\n    if: >-\n"
        "      github.event.pull_request.user.login == 'dependabot[bot]' &&\n"
        "      github.event.pull_request.head.repo.full_name == github.repository\n"
    ) in jobs("dependency-updates.yml")["rate"]


def test_the_rating_checks_out_the_default_branch_and_keeps_no_sign_in() -> None:
    """Never the pull request's code: its script would run with this workflow's trust."""
    rate = jobs("dependency-updates.yml")["rate"]

    assert actions(rate) == ["actions/checkout"]
    assert given(rate) == [
        "ref: ${{ github.event.repository.default_branch }}",
        "persist-credentials: false",
    ]


def test_the_apps_token_may_do_only_what_merging_takes() -> None:
    """Without these lines it would have everything that the App has."""
    assert given(jobs("dependency-updates.yml")["merge"]) == [
        "client-id: ${{ vars.AUTOMATION_CLIENT_ID }}",
        "private-key: ${{ secrets.AUTOMATION_PRIVATE_KEY }}",
        "permission-contents: write",
        "permission-pull-requests: write",
        "permission-workflows: write",
    ]


def merging_step(
    tmp_path: Path, job: str, name: str, gh: str, **environment: str
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    """Runs a step of "Dependency updates", with `gh` standing in for GitHub's CLI."""
    return step(tmp_path, "dependency-updates.yml", job, name, {"gh": gh}, **environment)


TITLE = "fix(deps): update `fastapi` to 0.169.0"
VIEW = "pr view 7 --json autoMergeRequest --jq .autoMergeRequest != null"
RETITLE = f"pr edit 7 --title {TITLE}"
TURN_ON = "pr merge 7 --auto --merge --match-head-commit abc123"
TURN_OFF = "pr merge 7 --disable-auto"


def merge_step(
    tmp_path: Path, merge: str, title: str, auto_merge: str
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    return merging_step(
        tmp_path,
        "merge",
        "Title it, and merge it once its checks pass",
        'if [ "$1 $2" = "pr view" ]; then echo "$AUTO_MERGE"; fi',
        MERGE=merge,
        TITLE=title,
        REASON="a reason",
        PR="7",
        HEAD_SHA="abc123",
        AUTO_MERGE=auto_merge,
    )


def test_what_may_merge_is_titled_and_then_set_to_merge(tmp_path: Path) -> None:
    result, calls = merge_step(tmp_path, "true", TITLE, "false")

    assert result.returncode == 0, result.stderr
    assert calls == [RETITLE, TURN_ON]


def test_auto_merge_is_turned_off_when_it_must_now_wait(tmp_path: Path) -> None:
    result, calls = merge_step(tmp_path, "false", TITLE, "true")

    assert result.returncode == 0, result.stderr
    assert calls == [VIEW, TURN_OFF, RETITLE]
    assert "a reason" in result.stdout


def test_what_must_wait_and_was_not_set_to_merge_is_only_titled(tmp_path: Path) -> None:
    result, calls = merge_step(tmp_path, "false", TITLE, "false")

    assert result.returncode == 0, result.stderr
    assert calls == [VIEW, RETITLE]


def test_no_answer_from_the_rating_counts_as_wait(tmp_path: Path) -> None:
    result, calls = merge_step(tmp_path, "", "", "true")

    assert result.returncode == 0, result.stderr
    assert calls == [VIEW, TURN_OFF]


def test_not_knowing_whether_it_is_set_to_merge_fails_the_job(tmp_path: Path) -> None:
    result, calls = merging_step(
        tmp_path,
        "merge",
        "Title it, and merge it once its checks pass",
        "exit 1",
        MERGE="false",
        TITLE=TITLE,
        REASON="a reason",
        PR="7",
        HEAD_SHA="abc123",
    )

    assert result.returncode != 0
    assert calls == [VIEW]


@pytest.mark.parametrize(
    ("file_pages", "merge"),
    [([[NEW_DIGEST]], "true"), ([[NEW_DIGEST], [changed("-a: 1", "+a: 2")]], "false")],
)
def test_every_page_of_what_github_lists_is_rated(
    tmp_path: Path, file_pages: list[Any], merge: str
) -> None:
    (tmp_path / "commits").write_text(json.dumps([[commit(DIGEST_MESSAGE)]]))
    (tmp_path / "files").write_text(json.dumps(file_pages))
    output = tmp_path / "output"

    result, calls = merging_step(
        tmp_path,
        "rate",
        "Rate it from its commit and the files it changes",
        'case "$*" in */commits*) cat "$PAGES/commits" ;; */files*) cat "$PAGES/files" ;; esac',
        PAGES=str(tmp_path),
        RUNNER_TEMP=str(tmp_path),
        GITHUB_OUTPUT=str(output),
        GH_REPO="owner/repo",
        BRANCH=DOCKER,
        PR="7",
    )

    assert result.returncode == 0, result.stderr
    assert calls == [
        f"api --paginate --slurp repos/owner/repo/pulls/7/{what}?per_page=100"
        for what in ("commits", "files")
    ]
    assert output.read_text().startswith(f"merge={merge}\n")
