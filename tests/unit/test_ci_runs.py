"""A newer push replaces the CI run of its pull request, and never a run of `develop` or `main`."""

import re

from workflows import WORKFLOWS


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
