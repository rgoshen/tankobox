"""What Dependabot is asked to propose: see the design of 2026-12-25 for dependency updates."""

import re
from pathlib import Path

SETTINGS = Path(__file__).parents[2] / ".github" / "dependabot.yml"


def entries() -> list[str]:
    """The text of each item of `updates`, in whatever order its keys are."""
    text = SETTINGS.read_text(encoding="utf-8")
    _, updates = text.split("\nupdates:\n")
    return re.split(r"^ {2}- ", updates, flags=re.MULTILINE)[1:]


def value(entry: str, key: str) -> str:
    found = re.search(rf"^(?: {{4}})?{key}: (\S+)$", entry, re.MULTILINE)
    assert found, f"no {key} in:\n{entry}"
    return found[1].strip('"')


def section(entry: str, key: str) -> str:
    """The lines under one of an entry's keys, without comments; empty if it has no such key."""
    found = re.search(rf"^ {{4}}{key}:\n((?:(?: {{6}}.*)?\n)*)", entry + "\n", re.MULTILINE)
    lines = found[1].splitlines() if found else []
    return "".join(f"{line}\n" for line in lines if not re.fullmatch(r"\s*(#.*)?", line))


def groups(entry: str) -> dict[str, str]:
    parts = re.split(r"^ {6}([\w-]+):\n", section(entry, "groups"), flags=re.MULTILINE)
    return dict(zip(parts[1::2], parts[2::2], strict=True))


def entry_for(ecosystem: str) -> str:
    (entry,) = [e for e in entries() if value(e, "package-ecosystem") == ecosystem]
    return entry


def test_it_watches_everything_that_names_a_dependency() -> None:
    watched = [(value(e, "package-ecosystem"), value(e, "directory")) for e in entries()]

    assert watched == [("uv", "/"), ("npm", "/web"), ("docker", "/"), ("github-actions", "/")]


def test_every_update_is_a_week_old_and_goes_to_develop() -> None:
    for entry in entries():
        assert value(entry, "target-branch") == "develop"
        assert section(entry, "schedule") == "      interval: weekly\n", entry
        # Nothing else, as an `exclude` or a number for one size of version would shorten the wait.
        assert section(entry, "cooldown") == "      default-days: 7\n", entry
        assert section(entry, "commit-message") == "      prefix: build\n      include: scope\n"


def test_the_updates_that_wait_do_not_stop_the_rest() -> None:
    """Major and held ones stay open for a person, and five is where Dependabot stops by default."""
    for entry in entries():
        assert value(entry, "open-pull-requests-limit") == "20"


def test_only_minor_and_patch_updates_are_grouped() -> None:
    """A major one comes alone, to be read by a person. So does every base image."""
    names = {value(e, "package-ecosystem"): list(groups(e)) for e in entries()}

    assert names == {
        "uv": ["python"],
        "npm": ["web", "web-tools"],
        "docker": [],
        "github-actions": ["actions"],
    }
    for entry in entries():
        for group in groups(entry).values():
            assert "        update-types: [minor, patch]\n" in group, group


def test_the_web_apps_tools_are_grouped_apart_from_what_it_ships() -> None:
    web = groups(entry_for("npm"))

    assert "        dependency-type: production\n" in web["web"]
    assert "        dependency-type: development\n" in web["web-tools"]


def test_the_actions_used_beside_a_key_are_updated_on_their_own() -> None:
    actions = groups(entry_for("github-actions"))["actions"]

    excluded = re.search(r"^ {8}exclude-patterns:\n((?: {10}- .*\n)+)", actions, re.MULTILINE)
    assert excluded
    assert re.findall(r'"(.*)"', excluded[1]) == [
        "actions/create-github-app-token",
        "actions/checkout",
    ]


def test_no_newer_python_is_offered_for_the_image() -> None:
    """Only its new digests: a newer version is named in more places than the Dockerfile."""
    assert section(entry_for("docker"), "ignore") == (
        "      - dependency-name: python\n"
        "        update-types:\n"
        '          - "version-update:semver-major"\n'
        '          - "version-update:semver-minor"\n'
    )
