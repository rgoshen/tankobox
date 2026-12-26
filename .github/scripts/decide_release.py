"""Says what develop needs, from what was merged into it since the last release, and from what only
main has, as the next release publishes that too.

    uv run python .github/scripts/decide_release.py [--closed ISO_TIME]

It runs on develop, with origin/main and all tags, and prints one word:

    release  updates that people will notice and nothing else to ask about: release them
    wait     such updates, and something a person must read first: open the release and leave it
    level    only updates that nobody will notice: bring main to develop, publishing nothing
    nothing  nothing to do

--closed is when a person last closed a release's pull request without merging it. The answer is
then "nothing", unless an update that would give it was merged since.

What it can't work out is an error, and anything it does not know is left to a person.
"""

import argparse
import datetime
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
PULL = re.compile(r"Merge pull request #\d+ from ([^/\s]+)/(\S+)")
# The types that check-title.sh allows, and of them those that people who run Tankobox notice.
TITLE = re.compile(r"(feat|fix|perf|refactor|docs|test|chore|build|ci)(\([^)]*\))?(!?): ")
NOTICED = {"feat", "fix", "perf"}


class Commit(NamedTuple):
    sha: str
    time: datetime.datetime
    parents: int
    subject: str
    body: str


class Pull(NamedTuple):
    merged: datetime.datetime
    update: bool
    noticed: bool
    # Whether a person must read it before it is released.
    own: bool


def commits(*arguments: str) -> list[Commit]:
    log = run("git", "log", "-z", "--format=%H%x00%ct%x00%P%x00%s%x00%b", *arguments)
    fields = log.split("\0")
    records = zip(*(fields[start::5] for start in range(5)), strict=False)
    return [
        Commit(
            sha,
            datetime.datetime.fromtimestamp(int(time), datetime.UTC),
            len(parents.split()),
            subject,
            body,
        )
        for sha, time, parents, subject, body in records
    ]


def only_dependabots(merge: str) -> bool:
    """Whether every commit that this merge brought is Dependabot's own."""
    brought = run("git", "log", "--format=%an%x00%ce", f"{merge}^1..{merge}^2")
    return all(line == DEPENDABOTS_COMMIT for line in brought.splitlines())


def pulls(since: str) -> list[Pull]:
    """The pull requests merged in this range, read from their merge commits."""
    found = []
    for commit in commits("--merges", since):
        merge = PULL.fullmatch(commit.subject)
        if not merge:
            continue
        title = TITLE.match(commit.body)
        if not title:
            found.append(Pull(commit.time, update=False, noticed=False, own=True))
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
        found.append(Pull(commit.time, update, noticed, own))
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


def decide(closed: datetime.datetime | None) -> str:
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

    if any(closed is None or update.merged > closed for update in updates):
        return answer
    return "nothing"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--closed", type=datetime.datetime.fromisoformat)
    print(decide(parser.parse_args().closed))


if __name__ == "__main__":
    main()
