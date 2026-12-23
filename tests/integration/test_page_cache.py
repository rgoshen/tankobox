import errno
import os
import shutil
from pathlib import Path

import pytest

from tankobox.infrastructure.page_cache import PageCache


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
