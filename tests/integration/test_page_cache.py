import errno
import logging
import os
import shutil
import time
from pathlib import Path

import pytest

from tankobox.infrastructure.page_cache import PageCache, Put


def test_cache_stays_under_its_limit(tmp_path: Path) -> None:
    cache = PageCache(tmp_path / "pages", max_bytes=1000)

    for key in ("a", "b", "c"):
        assert cache.put(key, "0", b"x" * 400)

    assert cache.get("a", "0") is None
    assert cache.get("c", "0") == b"x" * 400
    assert sum(p.stat().st_size for p in tmp_path.rglob("*") if p.is_file()) <= 1000


def test_the_least_recently_used_comic_goes_first(tmp_path: Path) -> None:
    cache = PageCache(tmp_path, max_bytes=1000)
    cache.put("a", "0", b"x" * 400)
    cache.put("b", "0", b"x" * 400)
    cache.get("a", "0")

    cache.put("c", "0", b"x" * 400)

    assert cache.get("b", "0") is None
    assert cache.get("a", "0") is not None


def test_a_comic_in_use_is_never_removed(tmp_path: Path) -> None:
    cache = PageCache(tmp_path, max_bytes=1000)
    cache.put("a", "0", b"x" * 600)

    with cache.pinned("a"):
        assert not cache.put("b", "0", b"x" * 600)
        assert cache.get("a", "0") is not None
    assert cache.put("b", "0", b"x" * 600)


def test_the_cache_is_found_again_after_a_restart(tmp_path: Path) -> None:
    first = PageCache(tmp_path, max_bytes=1000)
    first.put("old", "0", b"x" * 400)
    first.put("new", "0", b"x" * 400)
    os.utime(tmp_path / "old", (1, 1))
    (tmp_path / "new" / "left.tmp").write_bytes(b"x" * 999)

    again = PageCache(tmp_path, max_bytes=1000)
    again.put("third", "0", b"x" * 400)

    assert not (tmp_path / "new" / "left.tmp").exists()
    assert again.get("old", "0") is None
    assert again.get("new", "0") is not None


def test_files_vanishing_underneath_do_not_upset_the_count(tmp_path: Path) -> None:
    cache = PageCache(tmp_path, max_bytes=1000)
    cache.put("a", "0", b"x" * 900)
    (tmp_path / "a" / "0").unlink()

    assert cache.get("a", "0") is None
    assert cache.put("b", "0", b"x" * 900)
    shutil.rmtree(tmp_path)
    assert cache.put("c", "0", b"x" * 900)
    assert cache.get("c", "0") == b"x" * 900


def test_a_read_that_misses_while_the_file_is_written_keeps_the_count(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = PageCache(tmp_path, max_bytes=1000)
    write = os.fdopen

    def read_meanwhile(*args: object, **kwargs: object):
        cache.get("a", "0")
        return write(*args, **kwargs)

    monkeypatch.setattr(os, "fdopen", read_meanwhile)
    cache.put("a", "0", b"x" * 900)
    monkeypatch.undo()

    cache.put("b", "0", b"x" * 900)

    assert sum(p.stat().st_size for p in tmp_path.rglob("*") if p.is_file()) <= 1000


def test_a_full_disk_stores_nothing_and_leaves_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = PageCache(tmp_path, max_bytes=1000)

    def full(self: Path, target: Path) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    monkeypatch.setattr(Path, "replace", full)

    assert not cache.put("a", "0", b"x" * 100)
    assert not [p for p in tmp_path.rglob("*") if p.is_file()]


def test_a_failed_write_is_told_apart_from_no_room_and_is_soon_forgotten(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = PageCache(tmp_path, max_bytes=1000)
    assert cache.put("a", "0", b"x" * 2000) is Put.NO_ROOM
    assert not cache.failing

    def full(self: Path, target: Path) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    with monkeypatch.context() as broken:
        broken.setattr(Path, "replace", full)
        assert cache.put("a", "0", b"x") is Put.FAILED
    assert cache.failing
    assert cache.put("a", "0", b"x") is Put.STORED
    assert not cache.failing

    with monkeypatch.context() as broken:
        broken.setattr(Path, "replace", full)
        cache.put("a", "1", b"x")
    later = time.monotonic() + 61
    monkeypatch.setattr(time, "monotonic", lambda: later)
    assert not cache.failing


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read any folder")
def test_a_folder_that_cannot_be_read_does_not_stop_the_start(tmp_path: Path) -> None:
    PageCache(tmp_path, max_bytes=1000).put("good", "0", b"x")
    locked = tmp_path / "locked"
    locked.mkdir()
    locked.chmod(0)
    try:
        cache = PageCache(tmp_path, max_bytes=1000)

        assert cache.get("good", "0") == b"x"
        assert not cache.put("locked", "0", b"x")
    finally:
        locked.chmod(0o755)


def warnings_in(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [record for record in caplog.records if record.levelname == "WARNING"]


@pytest.mark.skipif(os.geteuid() == 0, reason="root may write to any folder")
def test_cache_folders_that_are_not_ours_are_named_once_at_start(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    first = PageCache(tmp_path, max_bytes=1000)
    for key in ("closed", "readonly", "good"):
        first.put(key, "0", b"x")
    # Which can't be removed, and so is part of the same line.
    (tmp_path / "readonly" / "left.tmp").write_bytes(b"half")
    (tmp_path / "closed").chmod(0o000)
    (tmp_path / "readonly").chmod(0o500)

    try:
        cache = PageCache(tmp_path, max_bytes=1000)

        assert cache.get("good", "0") == b"x"
    finally:
        (tmp_path / "closed").chmod(0o755)
        (tmp_path / "readonly").chmod(0o755)

    [warning] = warnings_in(caplog)
    assert warning.exc_info is None
    said = warning.getMessage()
    assert "2 folders of pages" in said
    assert str(tmp_path / "closed") in said
    # They are ours, so giving them to us again would change nothing.
    assert "sudo chmod -R u+rwX config" in said
    assert "chown" not in said


@pytest.mark.skipif(os.geteuid() == 0, reason="root may write to any folder")
def test_a_cache_that_cannot_be_made_is_named_at_start(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    folder = tmp_path / "cache"
    folder.mkdir()
    folder.chmod(0o500)

    try:
        PageCache(folder / "pages", max_bytes=1000)
    finally:
        folder.chmod(0o755)

    [warning] = warnings_in(caplog)
    assert f"1 folder of pages, such as {folder}," in warning.getMessage()


@pytest.mark.skipif(os.geteuid() == 0, reason="root may write to any folder")
def test_a_cache_that_cannot_be_listed_is_named_at_start(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    pages = tmp_path / "pages"
    pages.mkdir()
    pages.chmod(0o000)

    try:
        PageCache(pages, max_bytes=1000)
    finally:
        pages.chmod(0o755)

    [warning] = warnings_in(caplog)
    assert warning.exc_info is None
    assert f"1 folder of pages, such as {pages}," in warning.getMessage()


def test_cache_folders_that_are_ours_log_nothing(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    PageCache(tmp_path / "cache" / "pages", max_bytes=1000).put("good", "0", b"x")

    PageCache(tmp_path / "cache" / "pages", max_bytes=1000)

    assert warnings_in(caplog) == []


def tree(folder: Path) -> list[tuple[str, int | None]]:
    """Every file and folder below ``folder``, with the size of each file."""
    return sorted(
        (str(path.relative_to(folder)), path.stat().st_size if path.is_file() else None)
        for path in folder.rglob("*")
    )


def test_a_linked_folder_in_the_cache_is_left_alone(tmp_path: Path) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "a.tmp").write_bytes(b"not ours")
    (elsewhere / "big").write_bytes(b"x" * 2000)
    before = tree(elsewhere)
    pages = tmp_path / "pages"
    pages.mkdir()
    (pages / "link").symlink_to(elsewhere, target_is_directory=True)

    cache = PageCache(pages, max_bytes=1000)

    assert cache.put("other", "0", b"x") is Put.STORED
    assert tree(elsewhere) == before
    assert (pages / "link").is_symlink()


def test_a_linked_file_in_the_cache_is_neither_removed_nor_counted(tmp_path: Path) -> None:
    elsewhere = tmp_path / "elsewhere"
    elsewhere.write_bytes(b"x" * 2000)
    pages = tmp_path / "pages"
    PageCache(pages, max_bytes=1000).put("comic", "0", b"x")
    links = [pages / "comic" / "a.tmp", pages / "comic" / "1"]
    for link in links:
        link.symlink_to(elsewhere)

    cache = PageCache(pages, max_bytes=1000)

    assert all(link.is_symlink() for link in links)
    assert elsewhere.stat().st_size == 2000
    # The target's size is not taken for the cache's, which would push the comic out.
    assert cache.get("comic", "0") == b"x"


@pytest.mark.parametrize("linked", ["pages", "cache"])
def test_a_cache_that_is_a_link_is_not_used(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, linked: str
) -> None:
    elsewhere = tmp_path / "elsewhere"
    pages = tmp_path / "config" / "cache" / "pages"
    link = pages if linked == "pages" else pages.parent
    target = elsewhere if linked == "pages" else elsewhere / "pages"
    (target / "old").mkdir(parents=True)
    (target / "old" / "0").write_bytes(b"x" * 2000)
    (target / "old" / "a.tmp").write_bytes(b"not ours")
    before = tree(elsewhere)
    link.parent.mkdir(parents=True)
    link.symlink_to(elsewhere, target_is_directory=True)

    cache = PageCache(pages, max_bytes=1000)

    assert cache.put("new", "0", b"x") is Put.NO_ROOM
    assert not cache.has("old", "0")
    assert cache.get("old", "0") is None
    cache.discard("old")
    assert not cache.failing
    assert tree(elsewhere) == before
    assert link.is_symlink()
    [warning] = warnings_in(caplog)
    assert f"{link} is a link" in warning.getMessage()
    assert f"mount that folder at {pages.parent}" in warning.getMessage()


def test_a_cache_that_is_a_link_to_nothing_makes_nothing_there(tmp_path: Path) -> None:
    pages = tmp_path / "pages"
    pages.symlink_to(tmp_path / "gone", target_is_directory=True)

    cache = PageCache(pages, max_bytes=1000)

    assert cache.put("new", "0", b"x") is Put.NO_ROOM
    assert not (tmp_path / "gone").exists()


@pytest.mark.skipif(os.geteuid() == 0, reason="root may write to any folder")
@pytest.mark.parametrize("made", [True, False], ids=["with pages", "empty"])
def test_a_closed_cache_folder_is_counted_once(
    tmp_path: Path, caplog: pytest.LogCaptureFixture, made: bool
) -> None:
    folder = tmp_path / "cache"
    folder.mkdir()
    if made:
        (folder / "pages").mkdir()
    folder.chmod(0o000)

    try:
        PageCache(folder / "pages", max_bytes=1000)
    finally:
        folder.chmod(0o755)

    [warning] = warnings_in(caplog)
    assert f"1 folder of pages, such as {folder}," in warning.getMessage()
