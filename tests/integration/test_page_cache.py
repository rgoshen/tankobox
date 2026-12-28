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
    assert f"chown -R {os.geteuid()}:{os.getegid()} config" in said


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
