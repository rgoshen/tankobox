"""AGENTS.md is for coding agents that don't read CLAUDE.md. Both must say the same."""

from pathlib import Path

ROOT = Path(__file__).parents[2]


def instructions(name: str) -> str:
    """What follows the heading and the line that says who the file is for."""
    _, heading, rest = (ROOT / name).read_text().partition("\n## ")
    return heading + rest


def test_both_files_give_the_same_instructions() -> None:
    assert instructions("CLAUDE.md")
    assert instructions("AGENTS.md") == instructions("CLAUDE.md"), (
        "copy everything from the first ## of CLAUDE.md to AGENTS.md"
    )
