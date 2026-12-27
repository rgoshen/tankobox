"""Says what develop needs, from what was merged into it since the last release, and from what only
main has, as the next release publishes that too.

    python3 .github/scripts/decide_release.py [--closed-head SHA]

It runs on develop, with origin/main and all tags, and prints one word:

    release  updates that people will notice and nothing else to ask about: release them
    wait     such updates, and something a person must read first: open the release and leave it
    level    only updates that nobody will notice: bring main to develop, publishing nothing
    nothing  nothing to do

--closed-head is the last commit of the release's pull request that a person last closed without
merging it. The answer is then "nothing", unless an update that would give it was not in that one.

What it can't work out is an error, and anything it does not know is left to a person. The workflow
runs it on the runner's own Python 3.12, before it installs anything, so it uses the standard library
only.
"""

import argparse
import re
import sys
import tomllib
from typing import NamedTuple

from prepare_release import last_release, run

# An update comes from a branch of this repository named for Dependabot (a fork may name its own
# anything), under a title the rating gives, with nothing but Dependabot's commits on it.
UPDATES = "dependabot/"
OWNER = "rgoshen"
UPDATE_TYPES = {"fix", "build"}
UPDATE_SCOPE = "(deps)"
# The author's name and the committer's address of a commit Dependabot wrote and GitHub made.
DEPENDABOTS_COMMIT = "dependabot[bot]\0noreply@github.com"
SHA = re.compile(r"[0-9a-f]{40}")
PULL = re.compile(r"Merge pull request #\d+ from ([^/\s]+)/(\S+)")
# The types that check-title.sh allows, and of them those that people who run Tankobox notice.
TITLE = re.compile(r"(feat|fix|perf|refactor|docs|test|chore|build|ci)(\([^)]*\))?(!?): ")
NOTICED = {"feat", "fix", "perf"}


class Commit(NamedTuple):
    sha: str
    parents: int
    subject: str
    body: str


class Pull(NamedTuple):
    sha: str
    update: bool
    noticed: bool
    # Whether a person must read it before it is released.
    own: bool


def commits(*arguments: str) -> list[Commit]:
    log = run("git", "log", "-z", "--format=%H%x00%P%x00%s%x00%b", *arguments)
    fields = log.split("\0")
    records = zip(*(fields[start::4] for start in range(4)), strict=False)
    return [
        Commit(sha, len(parents.split()), subject, body) for sha, parents, subject, body in records
    ]


def only_dependabots(merge: str) -> bool:
    """Whether every commit that this merge brought is Dependabot's own, or a merge that only
    brought its branch up to date, as `gh pr update-branch` makes: one that adds nothing itself."""
    brought = run("git", "log", "--format=%H%x00%P%x00%an%x00%ce", f"{merge}^1..{merge}^2")
    for line in brought.splitlines():
        sha, parents, writer = line.split("\0", 2)
        if writer != DEPENDABOTS_COMMIT and (
            len(parents.split()) != 2 or run("git", "show", "--remerge-diff", "--format=", sha)
        ):
            return False
    return True


def pulls(since: str) -> list[Pull]:
    """The pull requests merged in this range, read from their merge commits."""
    found = []
    for commit in commits("--merges", since):
        merge = PULL.fullmatch(commit.subject)
        if not merge:
            continue
        title = TITLE.match(commit.body)
        if not title:
            found.append(Pull(commit.sha, update=False, noticed=False, own=True))
            continue
        kind, scope, breaking = title.groups()
        owner, branch = merge.groups()
        dependabots = owner == OWNER and branch.startswith(UPDATES)
        update = (
            dependabots
            and kind in UPDATE_TYPES
            and scope == UPDATE_SCOPE
            and only_dependabots(commit.sha)
        )
        noticed = kind in NOTICED or bool(breaking)
        # What people must act on waits for a person, even from an update. So does anything else
        # on a branch of Dependabot's: a person put it there.
        own = bool(breaking) or (not update and (noticed or dependabots))
        found.append(Pull(commit.sha, update, noticed, own))
    return found


def pushed_directly(since: str) -> bool:
    """Whether develop's own line has a commit that no pull request made."""
    # A commit with one parent may read as a merge, as `git cherry-pick -m 1` leaves one.
    return any(
        commit.parents != 2 or not PULL.fullmatch(commit.subject)
        for commit in commits("--first-parent", since)
    )


def adds_migration(since: str) -> bool:
    # Without renames, as a new migration may look like an old one that is gone.
    command = ["git", "diff", "--name-only", "--no-renames", "--diff-filter=A", since]
    return bool(run(*command, "--", "migrations/versions"))


def persons_work(base: str, tip: str) -> bool:
    """Whether `tip` has, and `base` has not, anything a person must read before it is published."""
    since = f"{base}..{tip}"
    return (
        any(pull.own for pull in pulls(since))
        or pushed_directly(since)
        # Three dots: what `tip` has added, and not what only `base` has removed.
        or adds_migration(f"{base}...{tip}")
    )


def decide(closed_head: str | None) -> str:
    last = last_release()
    # A release that is in main and has no tag was never published. Another merge into main would
    # publish it, and develop does not have it yet, so the checks above can't see it.
    project = tomllib.loads(run("git", "show", "origin/main:pyproject.toml"))
    main_version = project["project"]["version"]
    if not run("git", "tag", "--list", f"v{main_version}"):
        sys.exit(f"{main_version} is not published yet: see CONTRIBUTING.md, 'If publishing fails'")

    noticed = [pull for pull in pulls(f"{last}..HEAD") if pull.update and pull.noticed]
    # A hotfix that raised no version is only in main until develop is moved to it.
    own = persons_work(last, "HEAD") or persons_work("HEAD", "origin/main")
    if noticed:
        answer, updates = "wait" if own else "release", noticed
    elif own:
        return "nothing"
    else:
        answer, updates = "level", [pull for pull in pulls("origin/main..HEAD") if pull.update]

    if closed_head is not None:
        # Not by time: an update merged while that pull request was open is older than its closing.
        unseen = set(run("git", "rev-list", f"{closed_head}..HEAD").split())
        updates = [update for update in updates if update.sha in unseen]
    return answer if updates else "nothing"


def full_sha(text: str) -> str:
    """Nothing that Git would read as something else, as an empty value would be all of HEAD."""
    if not SHA.fullmatch(text):
        raise argparse.ArgumentTypeError(f"{text!r} is not a commit's full SHA")
    return text


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--closed-head", type=full_sha)
    print(decide(parser.parse_args().closed_head))


if __name__ == "__main__":
    main()
