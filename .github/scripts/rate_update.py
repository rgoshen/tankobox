"""Says whether one of Dependabot's pull requests may merge by itself, and what to title it.

  rate_update.py BRANCH COMMITS FILES CHANGES

COMMITS and FILES hold GitHub's JSON for the pull request's commits and changed files, and CHANGES
its comparison of the dependencies at the two ends of the pull request. It prints three lines for
$GITHUB_OUTPUT: merge, title (empty to leave the title) and reason.

Anything it can't rate waits for a person. The workflow runs it on the runner's own Python 3.12,
so it uses the standard library only.
"""

import json
import re
import sys
from pathlib import Path
from typing import Any

# These wait for a person. Node, pnpm and uv are each named in more files than Dependabot changes.
# The code uses parts of py7zr and rarfile that are not documented. git-cliff and setup-uv run where
# releases are prepared, and the two other actions in jobs that hold a key.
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
# Dependabot names only what it raised here, not what had to move with it.
LOCK_FILES = ("uv.lock", "web/pnpm-lock.yaml")
MAJOR = re.compile(r"([0-9]+)(\.|$)")
SMALL = {"version-update:semver-minor", "version-update:semver-patch"}
# How the branches made for develop begin. Dependabot names one
# dependabot/PACKAGE-MANAGER/DIRECTORY/TARGET-BRANCH/NAME, and leaves out a directory of `/`. Any
# other branch waits, so a new folder in .github/dependabot.yml must be added here.
FOR_DEVELOP = (
    "dependabot/uv/develop/",
    "dependabot/npm_and_yarn/web/develop/",
    "dependabot/docker/develop/",
    "dependabot/github_actions/develop/",
)

# What is read from the commit goes into the title and the workflow's log, so it may hold nothing
# that could end a line or start a command there.
NAME = re.compile(r"[A-Za-z0-9@/._-]+")
VERSION = re.compile(r"[A-Za-z0-9._+-]+")
FIELD = re.compile(r"(- |  )([a-z-]+): (.*)")
DIGEST = re.compile(r"@sha256:[0-9a-f]{64}(?![0-9A-Za-z])")


class UnratedError(Exception):
    """Why there is nothing to rate."""


def message_of(commits: Any) -> str:
    """The message of the pull request's only commit, if Dependabot wrote and signed it.

    GitHub verifies the committer's signature, not the author's, so a commit a person has amended
    keeps its author and shows as verified. Dependabot's own have GitHub's `web-flow` as committer.
    """
    if not isinstance(commits, list) or len(commits) != 1:
        raise UnratedError("it does not have exactly one commit")
    try:
        (commit,) = commits
        author = commit["author"]["login"]
        committer = commit["committer"]["login"]
        verified = commit["commit"]["verification"]["verified"]
        message = commit["commit"]["message"]
    except (KeyError, TypeError) as error:
        raise UnratedError("its commit is not one Dependabot signed") from error
    signed = author == "dependabot[bot]" and committer == "web-flow" and verified is True
    if not signed or not isinstance(message, str):
        raise UnratedError("its commit is not one Dependabot signed")
    return message


def updates_in(message: str) -> list[dict[str, str]]:
    """The entries of Dependabot's metadata, which is between `---` and `...` in the message."""
    unreadable = UnratedError("Dependabot's metadata can not be read")
    lines = message.replace("\r\n", "\n").split("\n")
    starts = [
        index + 2
        for index, line in enumerate(lines[:-1])
        if line == "---" and lines[index + 1] == "updated-dependencies:"
    ]
    if len(starts) != 1 or "..." not in lines[starts[0] :]:
        raise unreadable
    updates: list[dict[str, str]] = []
    for line in lines[starts[0] : lines.index("...", starts[0])]:
        field = FIELD.fullmatch(line)
        if not field:
            raise unreadable
        indent, key, value = field.groups()
        if len(value) > 1 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if indent == "- " and key == "dependency-name":
            updates.append({})
        elif indent == "- " or not updates or key in updates[-1]:
            raise unreadable
        updates[-1][key] = value
    if not updates or not all(
        NAME.fullmatch(update["dependency-name"])
        and ("dependency-version" not in update or VERSION.fullmatch(update["dependency-version"]))
        for update in updates
    ):
        raise unreadable
    return updates


def changes_only_digests(patch: Any) -> bool:
    """Whether every line changed differs from the one it replaces in nothing but a digest."""
    if not isinstance(patch, str):
        return False
    removed: list[str] = []
    added: list[str] = []
    replaced = 0
    # The extra line of context ends the last block of changes.
    for line in [*patch.split("\n"), " "]:
        if line.startswith("-"):
            removed.append(DIGEST.sub("@sha256:\0", line[1:]))
        elif line.startswith("+"):
            added.append(DIGEST.sub("@sha256:\0", line[1:]))
        # "\ No newline at end of file" does not end a block.
        elif not line.startswith("\\"):
            if removed != added:
                return False
            replaced += len(removed)
            removed, added = [], []
    return replaced > 0


def only_digests(files: Any) -> bool:
    # GitHub leaves "patch" out of a large change, which then can't be shown to be only a digest.
    return (
        isinstance(files, list)
        and len(files) > 0
        and all(
            isinstance(file, dict)
            and file.get("status") == "modified"
            and changes_only_digests(file.get("patch"))
            for file in files
        )
    )


def major_of(version: Any) -> int:
    """The number before the first dot, so that 0.x versions are all of one major."""
    found = MAJOR.match(version) if isinstance(version, str) else None
    if not found:
        raise UnratedError("a version in a lock file can not be read")
    return int(found[1])


def check_lock_files(files: Any, changes: Any) -> None:
    """No package in a changed lock file may get a major version it did not have."""
    unreadable = UnratedError("what it changes can not be read")
    if not isinstance(files, list):
        raise unreadable
    try:
        changed = {file["filename"] for file in files}
    except (KeyError, TypeError) as error:
        raise unreadable from error
    for lock in LOCK_FILES:
        if lock not in changed:
            continue
        majors: dict[str, dict[str, set[int]]] = {"added": {}, "removed": {}}
        try:
            for change in changes:
                if change["manifest"] == lock:
                    of_kind = majors[change["change_type"]]
                    of_kind.setdefault(change["name"], set()).add(major_of(change["version"]))
        except (KeyError, TypeError) as error:
            raise unreadable from error
        # An empty answer is not "no major": the comparison has not seen this lock file.
        if not any(majors.values()):
            raise UnratedError(f"GitHub lists no change of `{lock}`")
        for name, added in majors["added"].items():
            if added - majors["removed"].get(name, set()):
                named = isinstance(name, str) and NAME.fullmatch(name)
                package = f"`{name}`" if named else "a package"
                raise UnratedError(f"{package} gets a new major version in `{lock}`")


def title_of(branch: str, updates: list[dict[str, str]], new_digest: bool) -> str:
    names = list(dict.fromkeys(update["dependency-name"] for update in updates))
    quoted = [f"`{name}`" for name in names]
    if len(quoted) > 3:
        listed = f"{', '.join(quoted[:3])} and {len(quoted) - 3} more"
    elif len(quoted) > 1:
        listed = f"{', '.join(quoted[:-1])} and {quoted[-1]}"
    else:
        listed = quoted[0]

    tools_only = branch.startswith("dependabot/github_actions/") or all(
        update.get("dependency-type") == "direct:development" for update in updates
    )
    kind = "build(deps)" if tools_only else "fix(deps)"

    if new_digest:
        return f"{kind}: update the base image{'s' if len(names) > 1 else ''} {listed}"
    versions = {update.get("dependency-version") for update in updates}
    if len(names) == 1 and len(versions) == 1 and None not in versions:
        listed += f" to {versions.pop()}"
    return f"{kind}: update {listed}"


def rate(branch: str, commits: Any, files: Any, changes: Any) -> tuple[bool, str, str]:
    """Whether to merge, the title and the reason."""
    try:
        updates = updates_in(message_of(commits))
    except UnratedError as error:
        return False, "", str(error)

    # Dependabot gives no update type for a new digest, nor for some new Docker tags.
    untyped = [update for update in updates if "update-type" not in update]
    digests = branch.startswith("dependabot/docker/") and only_digests(files)
    title = title_of(branch, updates, digests and len(untyped) == len(updates))

    # A security fix is opened against main, so its branch does not name develop. It waits even
    # once it is moved there and rebased.
    if not branch.startswith(FOR_DEVELOP):
        return False, title, "it was not made for `develop`, as a security fix is not"
    held = [update["dependency-name"] for update in updates if update["dependency-name"] in HELD]
    if held:
        return False, title, f"a person updates `{held[0]}`"
    if any(update["update-type"] not in SMALL for update in updates if "update-type" in update):
        return False, title, "it is not only minor and patch updates"
    if untyped and not digests:
        return False, title, "Dependabot does not say how large the update is"
    try:
        check_lock_files(files, changes)
    except UnratedError as error:
        return False, title, str(error)
    return True, title, "only minor and patch updates"


def main() -> None:
    branch, *paths = sys.argv[1:]
    commits, files, changes = [json.loads(Path(path).read_text(encoding="utf-8")) for path in paths]
    merge, title, reason = rate(branch, commits, files, changes)
    print(f"merge={'true' if merge else 'false'}\ntitle={title}\nreason={reason}")


if __name__ == "__main__":
    main()
