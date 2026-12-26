"""Reads the jobs of the workflows, and runs one of their steps as GitHub would."""

import os
import re
import subprocess
import textwrap
from collections.abc import Mapping
from pathlib import Path

ROOT = Path(__file__).parents[1]
WORKFLOWS = ROOT / ".github" / "workflows"


def jobs(workflow: str) -> dict[str, str]:
    """The text of each job of a workflow."""
    _, text = (WORKFLOWS / workflow).read_text(encoding="utf-8").split("\njobs:\n")
    parts = re.split(r"^ {2}([\w-]+):\n", text, flags=re.MULTILINE)
    return dict(zip(parts[1::2], parts[2::2], strict=True))


def actions(job: str) -> list[str]:
    return re.findall(r"^ +(?:- )?uses: ([^@\s]+)@", job, re.MULTILINE)


def script(workflow: str, job: str, name: str) -> str:
    """What a step runs."""
    found = re.search(
        rf"- name: {re.escape(name)}\n(?: {{8}}.*\n)*? {{8}}run: \|\n((?:(?: {{10}}.*)?\n)+)",
        jobs(workflow)[job] + "\n",
    )
    assert found, f"no step named {name}"
    text = textwrap.dedent(found[1])
    assert "${{" not in text
    return text


def step(
    tmp_path: Path,
    workflow: str,
    job: str,
    name: str,
    stubs: Mapping[str, str],
    cwd: Path = ROOT,
    **environment: str,
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    """Runs one step, with a script standing in for each program of `stubs`.

    Returns how they were called, a line for each call: what `gh` was given, and for any other
    program its name too.
    """
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for program, body in stubs.items():
        called = "" if program == "gh" else f"{program} "
        stub = bin_dir / program
        stub.write_text(f'#!/usr/bin/env bash\nprintf \'%s\\n\' "{called}$*" >> "$CALLS"\n{body}\n')
        stub.chmod(0o755)
    calls = tmp_path / "calls"
    calls.touch()
    result = subprocess.run(
        ["bash", "-e", "-c", script(workflow, job, name)],
        cwd=cwd,
        env={
            **os.environ,
            "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
            "CALLS": str(calls),
            **environment,
        },
        capture_output=True,
        text=True,
        check=False,
    )
    return result, calls.read_text().splitlines()
