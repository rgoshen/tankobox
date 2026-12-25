from pathlib import Path

import pytest

from tankobox.application.ports.storage import PathOutsideRoot
from tankobox.infrastructure.safe_path import resolve_inside


@pytest.fixture
def root(tmp_path: Path) -> Path:
    root = tmp_path / "root"
    (root / "a" / "b").mkdir(parents=True)
    (tmp_path / "outside").mkdir()
    (root / "link-to-outside").symlink_to(tmp_path / "outside")
    (root / "link-to-inside").symlink_to(root / "a")
    return root


@pytest.mark.parametrize(
    "bad",
    [
        "..",
        "a/..",
        "a/../../etc",
        "/etc",
        "link-to-outside",
        "link-to-outside/not-there-yet",
        "a\x00b",
        "\ud800",
    ],
)
def test_paths_outside_root_are_refused(root: Path, bad: str) -> None:
    with pytest.raises(PathOutsideRoot):
        resolve_inside(root, bad)


@pytest.mark.parametrize(
    "relative, expected",
    [
        ("", ""),
        (".", ""),
        ("a/b", "a/b"),
        ("a//b/", "a/b"),
        ("link-to-inside/b", "a/b"),
        ("not-there-yet", "not-there-yet"),
        ("..a", "..a"),
    ],
)
def test_paths_inside_root_are_resolved(root: Path, relative: str, expected: str) -> None:
    assert resolve_inside(root, relative) == root.resolve() / expected


def test_a_root_that_is_itself_a_link_still_holds_its_files(root: Path, tmp_path: Path) -> None:
    (tmp_path / "alias").symlink_to(root)

    assert resolve_inside(tmp_path / "alias", "a") == root.resolve() / "a"
