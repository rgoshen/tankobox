"""Which runs CI cancels, and how it shares the slow tests out between its checks."""

import re

import pytest

from workflows import ROOT, WORKFLOWS, jobs


def test_only_the_older_runs_of_a_pull_request_are_cancelled() -> None:
    before_the_jobs, _ = (WORKFLOWS / "ci.yml").read_text(encoding="utf-8").split("\njobs:\n")
    found = re.search(
        r"^concurrency:\n {2}group: (.+)\n {2}cancel-in-progress: (.+)$",
        before_the_jobs,
        re.MULTILINE,
    )
    assert found, "ci.yml has no concurrency group"
    group, cancel = found.groups()
    assert cancel == "true"
    # A push has no pull request number. Its run's own id leaves it alone in its group.
    assert group == "ci-${{ github.event.pull_request.number || github.run_id }}"


def checks() -> dict[str, dict[str, str]]:
    """The entries of the container job's matrix, by the name of the check each one reports."""
    job = jobs("ci.yml")["container"]
    include = job.split("include:\n", 1)[1].split("\n    runs-on:", 1)[0]
    entries = [
        dict(re.findall(r"(\w+): (.+)", block))
        for block in re.split(r"^ {10}- ", include, flags=re.MULTILINE)[1:]
    ]
    return {entry.get("check", ""): entry for entry in entries}


def test_each_browser_and_the_timings_run_side_by_side() -> None:
    config = (ROOT / "web" / "playwright.config.ts").read_text(encoding="utf-8")
    projects = set(re.findall(r"\{ name: '(\w+)'", config))
    assert projects

    browser_checks = {f"browser tests ({project})" for project in projects}
    timings = "timings (20,000 comics)"
    assert set(checks()) == {"container (amd64)", "container (arm64)", timings} | browser_checks
    for project in projects:
        assert checks()[f"browser tests ({project})"]["browser"] == project
    assert checks()[timings]["browser"] == "chromium"
    assert checks()[timings]["timings"] == "true"


@pytest.mark.parametrize(
    ("command", "condition"),
    [
        ("run: bash tests/e2e/test_container.sh", "!matrix.browser"),
        (
            "run: pnpm --dir web e2e --project=${{ matrix.browser }} --grep-invert @scale",
            "matrix.browser && !matrix.timings",
        ),
        ("run: pnpm --dir web e2e --project=chromium --grep @scale", "matrix.timings"),
    ],
)
def test_each_check_runs_only_its_own_tests(command: str, condition: str) -> None:
    steps = jobs("ci.yml")["container"].split("\n      - ")
    (block,) = [step for step in steps if command in step]
    assert f"if: steps.changes.outputs.docs != 'true' && {condition}\n" in block


def test_the_guide_names_every_check_to_require() -> None:
    guide = (ROOT / "CONTRIBUTING.md").read_text(encoding="utf-8")
    required = guide.split("CI checks on `develop`", 1)[1].split("\n5. ", 1)[0]
    assert checks()
    for check in checks():
        assert f"`{check}`" in required
