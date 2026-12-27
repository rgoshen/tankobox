"""Gives the next release its version and its part of the changelog.

    uv run python .github/scripts/prepare_release.py [VERSION]

git-cliff works both out from the titles of the pull requests merged since the last release, by the
rules in cliff.toml. A VERSION given here is used instead, as for 1.0.0. The files are changed and
nothing is committed. It prints the version.
"""

import datetime
import re
import subprocess
import sys
import tomllib
from pathlib import Path

NUMBER = re.compile(r"(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)")

DATABASE = """This version upgrades the database when it first starts. Back up `/config` before you
update, as an older version can't open it afterwards.""".replace("\n", " ")


def run(*command: str) -> str:
    return subprocess.run(command, check=True, stdout=subprocess.PIPE, text=True).stdout.strip()


def parts(version: str) -> tuple[int, ...]:
    if not NUMBER.fullmatch(version):
        sys.exit(f"{version!r} is not a later version, such as 1.2.3")
    return tuple(int(part) for part in version.split("."))


def replace(name: str, pattern: str, text: str) -> None:
    """Replaces the one place that matches, and stops if there is not exactly one."""
    path = Path(name)
    changed, count = re.subn(pattern, lambda _: text, path.read_text(), flags=re.MULTILINE)
    if count != 1:
        sys.exit(f"{name} has {count} places for the version, not one")
    path.write_text(changed)


def put_first(name: str, entry: str) -> None:
    """Puts an entry before the newest one of a file that has the newest on top."""
    path = Path(name)
    before, heading, after = path.read_text().partition("\n## [")
    path.write_text(f"{before}\n{entry}\n{heading}{after}")


def has_lines(changes: str) -> bool:
    return "\n- " in changes


def last_release() -> str:
    """The tag of the last release. It stops unless this branch has it and is at its version."""
    last = run("git", "describe", "--tags", "--abbrev=0", "--match", "v*")
    newest = run("git", "tag", "--list", "v*", "--sort=-version:refname").splitlines()[0]
    if newest != last:
        missing = f"{newest[1:]} is not in this branch"
        sys.exit(f"{missing}: see CONTRIBUTING.md, 'If the daily run fails'")
    current = tomllib.loads(Path("pyproject.toml").read_text())["project"]["version"]
    if current != last[1:]:
        sys.exit(f"{current} is not published yet: see CONTRIBUTING.md, 'If publishing fails'")
    return last


def main() -> None:
    last = last_release()
    since = f"{last}..HEAD"

    if len(sys.argv) > 1:
        version = sys.argv[1]
    elif has_lines(run("git-cliff", since, "--strip", "all")):
        version = run("git-cliff", since, "--bumped-version")[1:]
    else:
        sys.exit(f"Nothing to release: nothing that people would notice was merged since {last}")
    if parts(version) <= parts(last[1:]):
        sys.exit(f"{version} is not a later version than {last[1:]}")

    changes = run("git-cliff", since, "--tag", f"v{version}", "--strip", "all")
    if not has_lines(changes):
        # An urgent fix is made on its own branch, with no pull request to take a title from.
        today = datetime.datetime.now(datetime.UTC).date()
        changes = f"## [{version}] - {today}\n\n### Fixed\n"

    if run("git", "diff", "--name-only", "--diff-filter=A", since, "--", "migrations/versions"):
        heading, _, rest = changes.partition("\n")
        changes = f"{heading}\n\n{DATABASE}\n{rest}"

    run("uv", "version", version, "--no-sync")
    replace("Dockerfile", r"^ARG VERSION=.*$", f"ARG VERSION={version}")
    image = "    image: ghcr.io/rgoshen/tankobox:"
    replace("compose.example.yml", f"^{re.escape(image)}.*$", image + version)
    put_first("CHANGELOG.md", changes)
    now = datetime.datetime.now(datetime.UTC)
    put_first(
        "SUMMARY.md",
        f"""## [{now:%Y-%m-%d %H:%M}] Commit Summary

**Change Type:** Docs
**Scope:** release {version}

**Summary:**
The version is {version}, and the changelog has what was merged since {last[1:]}.

**Rationale:**
Worked out from the titles of the pull requests, by the "Prepare release" workflow.

**References:**
- CONTRIBUTING.md: Make a release""",
    )
    print(version)


if __name__ == "__main__":
    main()
