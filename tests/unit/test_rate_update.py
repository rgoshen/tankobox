"""Whether one of Dependabot's pull requests may merge by itself, and what it is titled: see the
design of 2026-12-25 for dependency updates."""

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from test_dependabot_settings import entries, value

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
    "py7zr",
    "rarfile",
    "git-cliff",
    "astral-sh/setup-uv",
}

PYTHON = "dependabot/uv/develop/fastapi-0.169.0"
DOCKER = "dependabot/docker/develop/python-65a65fc"
ACTIONS = "dependabot/github_actions/develop/actions-1234abcd"
WEB = "dependabot/npm_and_yarn/web/develop/web-tools-3c5a708183"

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


def lock(filename: str = "uv.lock") -> dict[str, Any]:
    """A changed lock file, as GitHub lists the pull request's files."""
    return {"filename": filename, "status": "modified", "patch": "@@ -1 +1 @@\n-a\n+b"}


def change(
    name: str, version: str, change_type: str = "added", manifest: str = "uv.lock"
) -> dict[str, Any]:
    """As GitHub's comparison of dependencies lists it."""
    return {"change_type": change_type, "manifest": manifest, "name": name, "version": version}


def raised(name: str, old: str, new: str, manifest: str = "uv.lock") -> list[dict[str, Any]]:
    return [change(name, old, "removed", manifest), change(name, new, "added", manifest)]


def run(
    tmp_path: Path, branch: str, commits: str, files: str, changes: str = "[]"
) -> subprocess.CompletedProcess[str]:
    (tmp_path / "commits.json").write_text(commits)
    (tmp_path / "files.json").write_text(files)
    (tmp_path / "changes.json").write_text(changes)
    inputs = [tmp_path / f"{name}.json" for name in ("commits", "files", "changes")]
    return subprocess.run(
        [sys.executable, SCRIPT, branch, *inputs],
        capture_output=True,
        text=True,
        check=False,
    )


def rate(
    tmp_path: Path,
    *commits: Any,
    branch: str = PYTHON,
    files: list[Any] | None = None,
    changes: list[Any] | None = None,
) -> dict[str, str]:
    """The script's three answers. Every title it gives must pass the check of titles."""
    result = run(
        tmp_path,
        branch,
        json.dumps(commits or [commit()]),
        json.dumps(files or []),
        json.dumps(changes or []),
    )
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


@pytest.mark.parametrize(
    "branch",
    [
        "dependabot/uv/fastapi-0.169.0",
        "dependabot/uv/uv-0d1ab48cf8",
        "dependabot/npm_and_yarn/web/vite-8.4.5",
        "dependabot/npm_and_yarn/web/web-tools-3c5a708183",
        # `develop` is in the name, but is not the branch it was made for.
        "dependabot/npm_and_yarn/web/develop-tools-1.0.0",
        "dependabot/npm_and_yarn/develop/vite-8.4.5",
        "dependabot/uv/web/develop/fastapi-0.169.0",
    ],
)
def test_what_was_not_made_for_develop_waits_however_small(tmp_path: Path, branch: str) -> None:
    """A security fix is made for main. Moved to develop, it may be rebased to one commit."""
    text = message(update(update_type=PATCH))

    answer = rate(tmp_path, commit(text), branch=branch)

    assert answer["merge"] == "false"
    assert "made for `develop`" in answer["reason"]


def test_a_group_of_web_updates_merges(tmp_path: Path) -> None:
    """Its branch names the folder of the web app before `develop`."""
    names = ["vite", "vitest", "eslint", "prettier"]
    types = [MINOR, PATCH, MINOR, PATCH]
    updates = [
        update(name, "1.1.0", update_type, "direct:development")
        for name, update_type in zip(names, types, strict=True)
    ]
    changes = [
        one for name in names for one in raised(name, "1.0.0", "1.1.0", "web/pnpm-lock.yaml")
    ]
    files = [lock("web/package.json"), lock("web/pnpm-lock.yaml")]

    answer = rate(tmp_path, commit(message(*updates)), branch=WEB, files=files, changes=changes)

    assert answer["merge"] == "true", answer["reason"]
    assert answer["title"] == "build(deps): update `vite`, `vitest`, `eslint` and 1 more"


def test_an_update_of_every_entry_of_the_settings_is_made_for_develop(tmp_path: Path) -> None:
    """Each branch is named as Dependabot names it. A new folder must be made known to the
    script, or its updates all wait."""
    managers = {
        "uv": "uv",
        "npm": "npm_and_yarn",
        "docker": "docker",
        "github-actions": "github_actions",
    }
    for entry in entries():
        parts = [
            "dependabot",
            managers[value(entry, "package-ecosystem")],
            value(entry, "directory").strip("/"),
            value(entry, "target-branch"),
            "something-1.0.1",
        ]
        branch = "/".join(part for part in parts if part)

        answer = rate(tmp_path, branch=branch)

        assert answer["merge"] == "true", (branch, answer["reason"])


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


@pytest.mark.parametrize(
    "changes",
    [
        [*raised("fastapi", "0.168.4", "0.169.0"), *raised("starlette", "1.11.2", "1.12.0")],
        # Dependabot counts a 0.x version's minor as a minor update.
        raised("httpx", "0.28.1", "0.29.0"),
        # A package that goes brings nothing new with it.
        [*raised("a", "1.0.0", "1.0.1"), change("pycryptodomex", "3.23.0", "removed")],
        raised("gensync", "1.0.0-beta.2", "1.0.0"),
        raised("calendar", "2026.1", "2026.2"),
        # pnpm may keep two major versions of one package, and raise each.
        [*raised("semver", "6.3.1", "6.3.2"), *raised("semver", "7.7.0", "7.8.0")],
        # What a manifest asks for is not what is installed.
        [*raised("a", "1.0.0", "1.0.1"), change("b", ">= 9", manifest="pyproject.toml")],
    ],
)
def test_minor_and_patch_changes_of_a_lock_file_merge(tmp_path: Path, changes: list[Any]) -> None:
    answer = rate(tmp_path, files=[lock()], changes=changes)

    assert answer["merge"] == "true", answer["reason"]


@pytest.mark.parametrize(
    ("changes", "name"),
    [
        (raised("pytest-httpx", "0.36.2", "1.0.0"), "pytest-httpx"),
        (raised("starlette", "1.11.2", "2.0.0"), "starlette"),
        ([*raised("a", "1.0.0", "1.0.1"), change("pycryptodome", "3.23.0")], "pycryptodome"),
        # Another copy, of a major version there was none of.
        ([*raised("semver", "6.3.1", "6.3.2"), change("semver", "7.8.0")], "semver"),
        ([*raised("a", "9.0.0", "10.0.0")], "a"),
    ],
)
def test_a_major_that_only_a_lock_file_has_waits(
    tmp_path: Path, changes: list[Any], name: str
) -> None:
    """Dependabot names only what it was asked to raise, not what had to move with it."""
    answer = rate(tmp_path, files=[lock()], changes=changes)

    assert answer["merge"] == "false"
    assert answer["reason"] == f"`{name}` gets a new major version in `uv.lock`"
    assert answer["title"] == "fix(deps): update `fastapi` to 0.169.0"


def test_each_lock_file_is_rated_by_itself(tmp_path: Path) -> None:
    changes = [
        *raised("ws", "7.0.0", "8.0.0", "web/pnpm-lock.yaml"),
        change("ws", "8.1.0", "removed"),
        change("ws", "8.1.1"),
    ]

    answer = rate(tmp_path, files=[lock(), lock("web/pnpm-lock.yaml")], changes=changes)

    assert answer["merge"] == "false"
    assert answer["reason"] == "`ws` gets a new major version in `web/pnpm-lock.yaml`"


def test_only_the_lock_files_that_are_changed_are_rated(tmp_path: Path) -> None:
    answer = rate(tmp_path, files=[changed()], changes=[change("a", "2.0.0")])

    assert answer["merge"] == "true"


@pytest.mark.parametrize(
    ("files", "changes"),
    [
        ([lock()], []),
        ([lock()], raised("a", "1.0.0", "1.0.1", "pyproject.toml")),
        ([lock(), lock("web/pnpm-lock.yaml")], raised("a", "1.0.0", "1.0.1")),
    ],
)
def test_a_changed_lock_file_that_nothing_is_listed_for_waits(
    tmp_path: Path, files: list[Any], changes: list[Any]
) -> None:
    """An empty answer is not "no major"."""
    answer = rate(tmp_path, files=files, changes=changes)

    assert answer["merge"] == "false"
    assert answer["reason"].startswith("GitHub lists no change of ")


@pytest.mark.parametrize("version", ["v2.0.0", "1!2.0", "latest", "", " 1.0", "1x.0", None, 2])
@pytest.mark.parametrize("change_type", ["added", "removed"])
def test_a_version_that_cannot_be_read_waits(
    tmp_path: Path, version: Any, change_type: str
) -> None:
    changes = [*raised("a", "1.0.0", "1.0.1"), change("a", version, change_type)]

    assert rate(tmp_path, files=[lock()], changes=changes)["merge"] == "false"


@pytest.mark.parametrize(
    "odd",
    [
        None,
        "uv.lock",
        {"manifest": "uv.lock"},
        {"change_type": "added", "name": "a", "version": "1.0.0"},
        change("a", "1.0.0", "moved"),
        {**change("a", "1.0.0"), "name": None},
    ],
)
def test_a_comparison_of_another_shape_waits(tmp_path: Path, odd: Any) -> None:
    changes = [*raised("a", "1.0.0", "1.0.1"), odd]

    assert rate(tmp_path, files=[lock()], changes=changes)["merge"] == "false"


@pytest.mark.parametrize("value", ["null", "{}", '"x"', "[null]"])
def test_files_or_changes_that_are_not_a_list_wait(tmp_path: Path, value: str) -> None:
    for files, changes in [(value, "[]"), (json.dumps([lock()]), value)]:
        result = run(tmp_path, PYTHON, json.dumps([commit()]), files, changes)

        assert result.returncode == 0, result.stderr
        assert result.stdout.startswith("merge=false\n"), (files, changes)


def test_a_package_with_an_odd_name_is_not_echoed(tmp_path: Path) -> None:
    """`rate` allows three lines, in their order, and no `::`."""
    changes = [change("x\n::add-mask::y\nmerge=true", "2.0.0")]

    answer = rate(tmp_path, files=[lock()], changes=changes)

    assert answer["merge"] == "false"
    assert answer["reason"] == "a package gets a new major version in `uv.lock`"


@pytest.mark.parametrize(
    ("commits", "files", "changes"),
    [("not json", "[]", "[]"), ("[]", "not json", "[]"), ("[]", "[]", "not json")],
)
def test_input_that_is_not_json_fails(
    tmp_path: Path, commits: str, files: str, changes: str
) -> None:
    result = run(tmp_path, PYTHON, commits, files, changes)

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


def test_it_rates_each_new_state_of_a_pull_request_and_runs_on_nothing_else() -> None:
    """Without "synchronize", a commit added by a person would leave auto-merge on."""
    text = (WORKFLOWS / "dependency-updates.yml").read_text(encoding="utf-8")

    assert (
        "\non:\n"
        "  pull_request_target:\n"
        "    types: [opened, reopened, synchronize]\n"
        "    branches: [develop, main]\n"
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
    tmp_path: Path, merge: str, title: str, auto_merge: str, base: str = "develop"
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
        BASE=base,
        AUTO_MERGE=auto_merge,
    )


def test_what_may_merge_is_titled_and_then_set_to_merge(tmp_path: Path) -> None:
    result, calls = merge_step(tmp_path, "true", TITLE, "false")

    assert result.returncode == 0, result.stderr
    assert calls == [RETITLE, TURN_ON]


MOVE = "pr edit 7 --base develop"


@pytest.mark.parametrize("merge", ["true", "false", ""])
def test_what_is_opened_against_main_is_moved_to_develop_and_left(
    tmp_path: Path, merge: str
) -> None:
    """Security fixes: Dependabot opens them against the default branch only."""
    result, calls = merge_step(tmp_path, merge, TITLE, "false", base="main")

    assert result.returncode == 0, result.stderr
    assert calls == [VIEW, MOVE, RETITLE]
    assert "gh pr update-branch 7" in result.stdout


def test_what_could_not_be_rated_is_still_moved(tmp_path: Path) -> None:
    result, calls = merge_step(tmp_path, "", "", "true", base="main")

    assert result.returncode == 0, result.stderr
    assert calls == [VIEW, TURN_OFF, MOVE]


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


def rate_step(
    tmp_path: Path, file_pages: list[Any], change_pages: list[Any] | None, branch: str = DOCKER
) -> tuple[subprocess.CompletedProcess[str], list[str], str]:
    """Runs the rating step; with no `change_pages`, GitHub fails to compare."""
    (tmp_path / "commits").write_text(json.dumps([[commit(DIGEST_MESSAGE)]]))
    (tmp_path / "files").write_text(json.dumps(file_pages))
    if change_pages is not None:
        (tmp_path / "changes").write_text(json.dumps(change_pages))
    output = tmp_path / "output"
    output.touch()

    result, calls = merging_step(
        tmp_path,
        "rate",
        "Rate it from its commit and what it changes",
        'case "$*" in */commits*) cat "$PAGES/commits" ;; */files*) cat "$PAGES/files" ;;'
        ' */compare/*) cat "$PAGES/changes" ;; esac',
        PAGES=str(tmp_path),
        RUNNER_TEMP=str(tmp_path),
        GITHUB_OUTPUT=str(output),
        GH_REPO="owner/repo",
        BRANCH=branch,
        PR="7",
        BASE_SHA="base1",
        HEAD_SHA="head2",
    )
    return result, calls, output.read_text()


ASKED = [
    "api --paginate --slurp repos/owner/repo/pulls/7/commits?per_page=100",
    "api --paginate --slurp repos/owner/repo/pulls/7/files?per_page=100",
    "api --paginate --slurp repos/owner/repo/dependency-graph/compare/base1...head2",
]


@pytest.mark.parametrize(
    ("file_pages", "change_pages", "merge"),
    [
        ([[NEW_DIGEST]], [[]], "true"),
        ([[NEW_DIGEST], [changed("-a: 1", "+a: 2")]], [[]], "false"),
        # The major is on the second page of the comparison.
        (
            [[NEW_DIGEST], [lock()]],
            [raised("a", "1.0.0", "1.0.1"), [change("b", "2.0.0")]],
            "false",
        ),
    ],
)
def test_every_page_of_what_github_lists_is_rated(
    tmp_path: Path, file_pages: list[Any], change_pages: list[Any], merge: str
) -> None:
    result, calls, output = rate_step(tmp_path, file_pages, change_pages)

    assert result.returncode == 0, result.stderr
    assert calls == ASKED
    assert output.startswith(f"merge={merge}\n")


def test_a_comparison_that_fails_fails_the_step(tmp_path: Path) -> None:
    """With no answer the next job turns auto-merge off."""
    result, calls, output = rate_step(tmp_path, [[NEW_DIGEST]], None)

    assert result.returncode != 0
    assert calls == ASKED
    assert output == ""


def test_what_is_compared_is_what_would_merge() -> None:
    rating = jobs("dependency-updates.yml")["rate"]

    assert "\n          BASE_SHA: ${{ github.event.pull_request.base.sha }}\n" in rating
    assert "\n          HEAD_SHA: ${{ github.event.pull_request.head.sha }}\n" in rating
