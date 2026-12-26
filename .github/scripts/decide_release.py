"""Says what develop needs, from what was merged into it since the last release.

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

# Only a branch of this repository is Dependabot's: a fork may name its own anything.
UPDATES = "dependabot/"
OWNER = "rgoshen"
PULL = re.compile(r"Merge pull request #\d+ from ([^/\s]+)/(\S+)")
# The types that check-title.sh allows, and of them those that people who run Tankobox notice.
TITLE = re.compile(r"(feat|fix|perf|refactor|docs|test|chore|build|ci)(\([^)]*\))?(!?): ")
NOTICED = {"feat", "fix", "perf"}


class Commit(NamedTuple):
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
    fields = run("git", "log", "-z", "--format=%ct%x00%P%x00%s%x00%b", *arguments).split("\0")
    records = zip(fields[::4], fields[1::4], fields[2::4], fields[3::4], strict=False)
    return [
        Commit(
            datetime.datetime.fromtimestamp(int(time), datetime.UTC),
            len(parents.split()),
            subject,
            body,
        )
        for time, parents, subject, body in records
    ]


def pulls(since: str) -> list[Pull]:
    """The pull requests merged in this range, read from their merge commits."""
    found = []
    for commit in commits("--merges", since):
        merge = PULL.fullmatch(commit.subject)
        if not merge:
            continue
        owner, branch = merge.groups()
        update = owner == OWNER and branch.startswith(UPDATES)
        title = TITLE.match(commit.body)
        if not title:
            found.append(Pull(commit.time, update, noticed=False, own=True))
            continue
        kind, _, breaking = title.groups()
        noticed = kind in NOTICED or bool(breaking)
        # What people must act on waits for a person, even from an update.
        own = bool(breaking) or (noticed and not update)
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


def decide(closed: datetime.datetime | None) -> str:
    since = f"{last_release()}..HEAD"
    # A release that is in main and has no tag was never published. Another merge into main would
    # publish it, and develop does not have it yet, so the checks above can't see it.
    project = tomllib.loads(run("git", "show", "origin/main:pyproject.toml"))
    main_version = project["project"]["version"]
    if not run("git", "tag", "--list", f"v{main_version}"):
        sys.exit(f"{main_version} is not published yet: see CONTRIBUTING.md, 'If publishing fails'")

    merged = pulls(since)
    noticed = [pull for pull in merged if pull.update and pull.noticed]
    own = any(pull.own for pull in merged) or pushed_directly(since) or adds_migration(since)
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
