"""What ``LibraryFolders`` answers about folders on this computer.

``folders`` is the port, so that another implementation can be run against the same tests.
"""

import os
from pathlib import Path

import pytest

from tankobox.application.ports.folders import FolderUnreadable, LibraryFolders, OutsideLibraries
from tankobox.infrastructure.library_folders import LocalLibraryFolders


@pytest.fixture
def folders(tmp_path: Path) -> LibraryFolders:
    return LocalLibraryFolders(tmp_path)


@pytest.mark.parametrize("name", ["Invented 001.cbz", "Series", "notes.txt"])
def test_a_visible_file_or_folder_counts(
    folders: LibraryFolders, tmp_path: Path, name: str
) -> None:
    if "." in name:
        (tmp_path / name).write_bytes(b"x")
    else:
        (tmp_path / name).mkdir()

    assert folders.holds_anything("")


def test_an_empty_folder_holds_nothing(folders: LibraryFolders) -> None:
    assert not folders.holds_anything("")


def test_hidden_and_system_names_and_links_do_not_count(
    folders: LibraryFolders, tmp_path: Path
) -> None:
    (tmp_path / ".DS_Store").write_bytes(b"x")
    (tmp_path / "@eaDir").mkdir()
    (tmp_path / "__MACOSX").mkdir()
    # A scan follows no link, so a link alone leaves nothing to scan.
    (tmp_path / "link.cbz").symlink_to(tmp_path / ".DS_Store")

    assert not folders.holds_anything("")


def test_a_folder_inside_is_asked_about(folders: LibraryFolders, tmp_path: Path) -> None:
    (tmp_path / "a").mkdir()

    assert not folders.holds_anything("a")


def test_a_folder_that_is_not_there_is_unreadable(folders: LibraryFolders) -> None:
    with pytest.raises(FolderUnreadable):
        folders.holds_anything("missing")


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read whatever the permissions say")
def test_a_folder_that_may_not_be_read_says_why(folders: LibraryFolders, tmp_path: Path) -> None:
    (tmp_path / "locked").mkdir(mode=0o000)
    try:
        with pytest.raises(FolderUnreadable, match="PUID"):
            folders.holds_anything("locked")
    finally:
        (tmp_path / "locked").chmod(0o755)


def test_a_path_outside_the_libraries_folder_is_refused(folders: LibraryFolders) -> None:
    with pytest.raises(OutsideLibraries):
        folders.holds_anything("..")
