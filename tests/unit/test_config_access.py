"""What the log advises for folders that can't be written to: advice that changes nothing
would have the warning come back at every start.
"""

import os
from pathlib import Path

import pytest

from tankobox.infrastructure.config_access import not_writable


def folder(path: Path, mode: int = 0o755) -> Path:
    path.mkdir()
    path.chmod(mode)
    return path


def owned_by_another(monkeypatch: pytest.MonkeyPatch, *theirs: Path) -> None:
    """As if ``theirs`` belonged to another user, which only root could make so."""
    stat = Path.stat

    def of_another(path: Path, *, follow_symlinks: bool = True) -> os.stat_result:
        result = stat(path, follow_symlinks=follow_symlinks)
        if path not in theirs:
            return result
        fields = list(result)
        fields[4] = os.geteuid() + 1
        return os.stat_result(fields)

    monkeypatch.setattr(Path, "stat", of_another)


def user() -> str:
    return f"{os.geteuid()}:{os.getegid()}"


def test_a_folder_of_another_user_is_to_be_given_to_ours(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    theirs = folder(tmp_path / "ab")
    owned_by_another(monkeypatch, theirs)

    said = not_writable("covers", [theirs])

    assert said.endswith(f"give your config folder to that user: sudo chown -R {user()} config")
    assert "chmod" not in said


@pytest.mark.parametrize("mode", [0o500, 0o300, 0o000])
def test_a_folder_of_ours_that_forbids_it_is_to_have_its_permissions_changed(
    tmp_path: Path, mode: int
) -> None:
    ours = folder(tmp_path / "ab", mode)

    said = not_writable("covers", [ours])

    ours.chmod(0o755)
    assert said.endswith(
        "let its owner read, write and open your config folder: sudo chmod -R u+rwX config"
    )
    assert "chown" not in said


def test_folders_of_both_kinds_are_advised_on_at_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    theirs, ours = folder(tmp_path / "ab"), folder(tmp_path / "cd", 0o500)
    owned_by_another(monkeypatch, theirs)

    said = not_writable("covers", [theirs, ours])

    assert "2 folders of covers" in said
    assert said.endswith(f"sudo chown -R {user()} config && sudo chmod -R u+rwX config")


def test_a_folder_that_neither_would_change_is_not_given_either(tmp_path: Path) -> None:
    # As on a disk that is mounted read-only.
    said = not_writable("covers", [folder(tmp_path / "ab")])

    assert said.endswith("Check that your config folder is not on a read-only disk.")
    assert "sudo" not in said
