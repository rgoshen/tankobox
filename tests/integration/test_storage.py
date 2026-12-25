import errno
import itertools
import logging
import os
import socket
import sys
import unicodedata
from collections.abc import Callable, Iterator
from pathlib import Path
from types import TracebackType
from typing import Self

import pytest

from tankobox.domain.comic import LibraryType
from tankobox.infrastructure.safe_path import PathOutsideRoot
from tankobox.infrastructure.storage import (
    DiskFile,
    LocalStorage,
    Skipped,
    Storage,
    StorageStatus,
    StorageUnavailable,
    storage_for,
)
from tankobox.infrastructure.tables import Library

needs_permissions = pytest.mark.skipif(
    os.geteuid() == 0, reason="root can read and write whatever the permissions say"
)


@pytest.fixture
def root(tmp_path: Path) -> Path:
    root = tmp_path / "libraries" / "comics"
    root.mkdir(parents=True)
    return root


@pytest.fixture
def lock() -> Iterator[Callable[[Path, int], None]]:
    """Changes a folder's permissions, and puts them back so that it can be removed."""
    locked: list[Path] = []

    def change(path: Path, mode: int) -> None:
        locked.append(path)
        path.chmod(mode)

    yield change
    for path in locked:
        path.chmod(0o755)


class LocalHarness:
    """What the contract tests need to set up a backend. Plan 2 adds one for rclone."""

    def __init__(self, root: Path, lock: Callable[[Path, int], None]) -> None:
        self.root = root
        self._lock = lock
        self.storage: Storage = LocalStorage(root)

    def write(self, path: str, data: bytes) -> None:
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)

    def make_unlistable(self, path: str) -> None:
        if os.geteuid() == 0:
            pytest.skip("root can list any folder")
        self._lock(self.root / path, 0o000)

    def disappear(self) -> None:
        self.root.rename(self.root.with_name("gone"))


@pytest.fixture
def local_storage(root: Path, lock: Callable[[Path, int], None]) -> LocalHarness:
    return LocalHarness(root, lock)


@pytest.fixture(params=["local_storage"])  # plan 2 adds rclone to this list
def backend(request: pytest.FixtureRequest) -> LocalHarness:
    harness: LocalHarness = request.getfixturevalue(request.param)
    harness.write("one.cbz", b"0123456789")
    harness.write("Series/two.cbz", b"two")
    harness.write("Series/Extra/three.cbz", b"")
    return harness


def paths(files: Iterator[DiskFile]) -> list[str]:
    return [file.relative_path for file in files]


# The contract every backend must meet


def test_walk_lists_every_file_with_its_size_and_time(backend: LocalHarness) -> None:
    found = {file.relative_path: file for file in backend.storage.walk()}

    assert set(found) == {"one.cbz", "Series/two.cbz", "Series/Extra/three.cbz"}
    assert [found[name].size for name in sorted(found)] == [0, 3, 10]
    assert all(file.mtime_ns > 0 for file in found.values())


def test_folders_lists_the_folders_in_a_folder(backend: LocalHarness) -> None:
    assert backend.storage.folders("") == ["Series"]
    assert backend.storage.folders("Series") == ["Extra"]


def test_a_source_can_be_sought_and_read(backend: LocalHarness) -> None:
    source = backend.storage.source("one.cbz")

    with source.open() as stream:
        stream.seek(4)
        assert stream.read(3) == b"456"
        stream.seek(-2, os.SEEK_END)
        assert stream.read() == b"89"
    assert source.name == "one.cbz"


def test_a_missing_file_is_an_os_error(backend: LocalHarness) -> None:
    with pytest.raises(FileNotFoundError):
        backend.storage.source("not-there.cbz").open()


def test_a_folder_that_cannot_be_listed_stops_the_walk(backend: LocalHarness) -> None:
    backend.make_unlistable("Series")

    with pytest.raises(StorageUnavailable):
        list(backend.storage.walk())
    with pytest.raises(StorageUnavailable, match="PUID"):
        backend.storage.folders("Series")


def test_a_storage_that_has_gone_is_offline(backend: LocalHarness) -> None:
    assert backend.storage.check() is StorageStatus.OK

    backend.disappear()

    assert backend.storage.check() is StorageStatus.OFFLINE
    with pytest.raises(StorageUnavailable):
        list(backend.storage.walk())


def test_the_write_test_leaves_nothing_behind(backend: LocalHarness) -> None:
    before = sorted(backend.root.rglob("*"))

    access = backend.storage.probe_write()

    assert access.writable
    assert access.reason is None
    assert sorted(backend.root.rglob("*")) == before


# Local folders


def test_hidden_and_system_names_are_skipped(root: Path) -> None:
    for name in (
        ".tankobox-trash",
        "@eaDir",
        "#recycle",
        "#snapshot",
        "$RECYCLE.BIN",
        "System Volume Information",
        "lost+found",
        "__MACOSX",
        "$Recycle.Bin copy",
    ):
        (root / name).mkdir()
        (root / name / "x.cbz").write_bytes(b"x")
    (root / ".tankobox-probe-left-over").write_bytes(b"")
    (root / "._one.cbz").write_bytes(b"x")
    storage = LocalStorage(root)

    assert paths(storage.walk()) == ["$Recycle.Bin copy/x.cbz"]
    assert storage.folders("") == ["$Recycle.Bin copy"]


@needs_permissions
def test_an_unreadable_system_folder_does_not_matter(
    root: Path, lock: Callable[[Path, int], None]
) -> None:
    (root / "lost+found").mkdir()
    lock(root / "lost+found", 0o000)

    assert paths(LocalStorage(root).walk()) == []


@needs_permissions
@pytest.mark.parametrize("mode", [0o400, 0o100], ids=["not searchable", "not listable"])
def test_a_folder_needs_both_read_and_search(
    root: Path, lock: Callable[[Path, int], None], mode: int
) -> None:
    lock(root, mode)

    assert LocalStorage(root).check() is StorageStatus.OFFLINE
    with pytest.raises(StorageUnavailable, match="PGID"):
        LocalStorage(root).folders("")


def test_links_are_not_followed_and_are_counted(
    root: Path, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    (root / "real").mkdir()
    (root / "real" / "a.cbz").write_bytes(b"a")
    (tmp_path / "secret").mkdir()
    (tmp_path / "secret" / "s.cbz").write_bytes(b"s")
    (root / "inside").symlink_to(root / "real")
    (root / "outside").symlink_to(tmp_path / "secret")
    (root / "file.cbz").symlink_to(root / "real" / "a.cbz")
    (root / "broken").symlink_to(root / "nothing")
    caplog.set_level(logging.INFO)

    assert paths(LocalStorage(root).walk()) == ["real/a.cbz"]
    assert "skipped 4 symbolic link(s)" in caplog.text


def test_only_regular_files_are_listed(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    os.mkfifo(root / "pipe.cbz")
    # A socket's path has a short limit, so it is bound from inside the folder.
    monkeypatch.chdir(root)
    with socket.socket(socket.AF_UNIX) as server:
        server.bind("socket.cbz")

        assert paths(LocalStorage(root).walk()) == []


def test_the_picker_hides_links_that_lead_outside(root: Path, tmp_path: Path) -> None:
    (root / "real").mkdir()
    (tmp_path / "secret").mkdir()
    (root / "inside").symlink_to(root / "real")
    (root / "outside").symlink_to(tmp_path / "secret")
    storage = LocalStorage(root)

    assert storage.folders("") == ["inside", "real"]
    with pytest.raises(PathOutsideRoot):
        storage.folders("outside")


def test_folders_are_sorted_without_regard_to_case(root: Path) -> None:
    for name in ("beta", "Alpha", "gamma"):
        (root / name).mkdir()

    assert LocalStorage(root).folders("") == ["Alpha", "beta", "gamma"]


def test_a_source_that_leads_outside_is_refused(root: Path, tmp_path: Path) -> None:
    (root / "a").mkdir()
    (root / "a" / "x.cbz").write_bytes(b"mine")
    (tmp_path / "other").mkdir()
    (tmp_path / "other" / "x.cbz").write_bytes(b"not mine")
    storage = LocalStorage(root)
    source = storage.source("a/x.cbz")

    # Swapped for a link after the source was made.
    (root / "a").rename(root / "moved")
    (root / "a").symlink_to(tmp_path / "other")

    with pytest.raises(PathOutsideRoot):
        source.open()
    with pytest.raises(PathOutsideRoot):
        storage.source("a/x.cbz")


def test_an_image_folder_has_a_local_path(root: Path) -> None:
    (root / "chapter").mkdir()

    assert LocalStorage(root).source("chapter").local_path == (root / "chapter").resolve()


def library_at(root_path: str) -> Library:
    return Library(name="x", type=LibraryType.COMICS, location="local", root_path=root_path)


def test_storage_for_opens_a_library_below_the_libraries_folder(root: Path) -> None:
    (root / "a.cbz").write_bytes(b"a")

    assert paths(storage_for(library_at("comics"), root.parent).walk()) == ["a.cbz"]
    assert paths(storage_for(library_at(""), root.parent).walk()) == ["comics/a.cbz"]


def test_a_library_that_now_leads_outside_is_offline(root: Path, tmp_path: Path) -> None:
    (root / "series").mkdir()
    storage = storage_for(library_at("comics/series"), root.parent)
    (tmp_path / "elsewhere" / "series").mkdir(parents=True)
    (tmp_path / "elsewhere" / "series" / "s.cbz").write_bytes(b"s")

    root.rename(root.with_name("moved"))
    root.symlink_to(tmp_path / "elsewhere")

    assert storage.check() is StorageStatus.OFFLINE
    assert not storage.probe_write().writable
    assert list((tmp_path / "elsewhere" / "series").iterdir()) == [
        tmp_path / "elsewhere" / "series" / "s.cbz"
    ]
    with pytest.raises(StorageUnavailable, match="outside"):
        list(storage.walk())
    with pytest.raises(StorageUnavailable):
        storage.source("s.cbz")


def test_only_local_libraries_have_storage_yet(root: Path) -> None:
    library = library_at("comics")
    library.location = "cloud"

    with pytest.raises(ValueError, match="cloud"):
        storage_for(library, root.parent)


def test_paths_are_compared_in_nfc_and_opened_as_named(root: Path) -> None:
    name = unicodedata.normalize("NFD", "が.cbz")
    (root / name).write_bytes(b"ga")
    storage = LocalStorage(root)

    (file,) = storage.walk()

    assert file.relative_path == unicodedata.normalize("NFC", name)
    # Either form may come back from the file system, but it is what opens the file.
    assert file.disk_path == next(root.iterdir()).name
    with storage.source(file.disk_path).open() as stream:
        assert stream.read() == b"ga"


# What file systems can do that this one may not: names are made up and listings faked.


class FakeEntry:
    def __init__(self, name: str, *, folder: bool = False, vanished: bool = False) -> None:
        self.name = name
        self._folder = folder
        self._vanished = vanished

    def is_symlink(self) -> bool:
        return False

    def is_dir(self, *, follow_symlinks: bool = True) -> bool:
        return self._folder

    def is_file(self, *, follow_symlinks: bool = True) -> bool:
        return not self._folder

    def stat(self, *, follow_symlinks: bool = True) -> os.stat_result:
        if self._vanished:
            raise FileNotFoundError(errno.ENOENT, "gone")
        return os.stat_result((0, 0, 0, 0, 0, 0, 1, 0, 0, 0))


class FakeListing:
    def __init__(self, entries: list[FakeEntry], failure: OSError | None) -> None:
        self._entries = entries
        self._failure = failure

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self, kind: type[BaseException] | None, value: BaseException | None, trace: TracebackType
    ) -> None:
        return None

    def __iter__(self) -> Iterator[FakeEntry]:
        yield from self._entries
        if self._failure:
            raise self._failure


def fake_listing(
    monkeypatch: pytest.MonkeyPatch, *entries: FakeEntry, failure: OSError | None = None
) -> None:
    monkeypatch.setattr(
        "tankobox.infrastructure.storage.os.scandir",
        lambda _: FakeListing(list(entries), failure),
    )


def test_a_listing_that_fails_part_way_is_not_taken_as_the_whole(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake_listing(monkeypatch, FakeEntry("a.cbz"), failure=OSError(errno.EIO, "I/O error"))

    with pytest.raises(StorageUnavailable, match="I/O error"):
        list(LocalStorage(root).walk())


def test_a_file_that_vanishes_is_skipped(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_listing(monkeypatch, FakeEntry("a.cbz", vanished=True), FakeEntry("b.cbz"))

    assert paths(LocalStorage(root).walk()) == ["b.cbz"]


def test_two_names_that_differ_only_in_form_are_reported(
    root: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    composed = unicodedata.normalize("NFC", "が.cbz")
    decomposed = unicodedata.normalize("NFD", "が.cbz")
    fake_listing(monkeypatch, FakeEntry(decomposed), FakeEntry(composed))
    skipped: list[Skipped] = []

    (file,) = LocalStorage(root).walk(skipped.append)

    # The composed name is kept, so that adding a copy doesn't change which file a comic is.
    assert file.disk_path == composed
    assert [item.path for item in skipped] == [decomposed]
    assert "same name" in skipped[0].reason
    # With nothing to report to, it is logged instead.
    assert len(list(LocalStorage(root).walk())) == 1
    assert "same name" in caplog.text


@pytest.mark.parametrize("folder", [False, True])
def test_a_name_that_is_not_utf8_is_reported(
    root: Path, monkeypatch: pytest.MonkeyPatch, folder: bool
) -> None:
    fake_listing(monkeypatch, FakeEntry("bad-\udcff", folder=folder))
    skipped: list[Skipped] = []
    storage = LocalStorage(root)

    assert list(storage.walk(skipped.append)) == []
    assert [item.path for item in skipped] == ["bad-\\udcff"]
    assert "UTF-8" in skipped[0].reason
    assert storage.folders("") == []


@pytest.mark.skipif(sys.platform == "darwin", reason="macOS refuses names that are not UTF-8")
def test_a_real_name_that_is_not_utf8_is_reported(root: Path) -> None:
    Path(os.fsdecode(os.fsencode(root) + b"/bad-\xff.cbz")).write_bytes(b"x")
    skipped: list[Skipped] = []

    assert list(LocalStorage(root).walk(skipped.append)) == []
    assert len(skipped) == 1


# The write test


@needs_permissions
def test_a_folder_without_write_permission_names_puid_and_pgid(
    root: Path, lock: Callable[[Path, int], None]
) -> None:
    lock(root, 0o500)

    access = LocalStorage(root).probe_write()

    assert not access.writable
    assert access.reason is not None
    assert "PUID" in access.reason and "PGID" in access.reason


@pytest.mark.parametrize(
    "code, words", [(errno.EROFS, "read-only"), (errno.ENOSPC, "No space left")]
)
def test_why_a_folder_cannot_be_written_is_said(
    root: Path, monkeypatch: pytest.MonkeyPatch, code: int, words: str
) -> None:
    def refuse(*args: object) -> int:
        raise OSError(code, os.strerror(code))

    monkeypatch.setattr("tankobox.infrastructure.storage.os.open", refuse)

    access = LocalStorage(root).probe_write()

    assert not access.writable
    assert words in str(access.reason)


def test_the_probe_is_removed_when_closing_it_fails(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    real_close = os.close

    def fail(descriptor: int) -> None:
        real_close(descriptor)
        raise OSError(errno.EIO, "I/O error")

    monkeypatch.setattr("tankobox.infrastructure.storage.os.close", fail)

    assert not LocalStorage(root).probe_write().writable
    assert list(root.iterdir()) == []


def test_the_write_test_writes_something(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def full(descriptor: int, data: bytes) -> int:
        raise OSError(errno.ENOSPC, os.strerror(errno.ENOSPC))

    monkeypatch.setattr("tankobox.infrastructure.storage.os.write", full)

    access = LocalStorage(root).probe_write()

    assert not access.writable
    assert "No space left" in str(access.reason)
    assert list(root.iterdir()) == []


def test_a_write_that_stops_short_is_a_full_disk(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("tankobox.infrastructure.storage.os.write", lambda *args: 1)

    assert "No space left" in str(LocalStorage(root).probe_write().reason)
    assert list(root.iterdir()) == []


def test_a_probe_that_cannot_be_removed_is_not_counted_as_writable(
    root: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def refuse(self: Path, missing_ok: bool = False) -> None:
        raise PermissionError(errno.EPERM, "Operation not permitted")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", refuse)
        access = LocalStorage(root).probe_write()
        (left,) = root.iterdir()
        again = LocalStorage(root).probe_write()

        # Named, so that it can be removed by hand, and no second one is made.
        assert list(root.iterdir()) == [left]

    for result in (access, again):
        assert not result.writable
        assert left.name in str(result.reason)
    assert "could not be removed" in caplog.text
    # Once it can be, it is.
    assert LocalStorage(root).probe_write().writable
    assert list(root.iterdir()) == []


def test_only_its_own_test_files_are_cleared_away(root: Path) -> None:
    (root / ".tankobox-probe-notes").write_bytes(b"not ours")
    (root / f".tankobox-probe-{'0' * 32}").write_bytes(b"left by a crash")
    (root / f".tankobox-probe-{'1' * 32}").mkdir()

    assert LocalStorage(root).probe_write().writable
    assert sorted(path.name for path in root.iterdir()) == [
        f".tankobox-probe-{'1' * 32}",
        ".tankobox-probe-notes",
    ]


# A share that drops, or a folder that is replaced, while it is being walked


class Watched:
    """A real listing entry that runs a hook before it is examined."""

    def __init__(self, entry: os.DirEntry[str], before: Callable[[str], None]) -> None:
        self.name = entry.name
        self._entry = entry
        self._before = before

    def is_symlink(self) -> bool:
        return self._entry.is_symlink()

    def is_dir(self, *, follow_symlinks: bool = True) -> bool:
        return self._entry.is_dir(follow_symlinks=follow_symlinks)

    def is_file(self, *, follow_symlinks: bool = True) -> bool:
        return self._entry.is_file(follow_symlinks=follow_symlinks)

    def stat(self, *, follow_symlinks: bool = True) -> os.stat_result:
        self._before(self.name)
        return self._entry.stat(follow_symlinks=follow_symlinks)


def watch(
    monkeypatch: pytest.MonkeyPatch,
    before_stat: Callable[[str], None] = lambda name: None,
    after_listing: Callable[[], None] = lambda: None,
) -> None:
    real = os.scandir

    class Listing:
        def __init__(self, target: int | Path) -> None:
            with real(target) as found:
                self._entries = [Watched(entry, before_stat) for entry in found]
            after_listing()

        def __enter__(self) -> Self:
            return self

        def __exit__(self, *args: object) -> None:
            return None

        def __iter__(self) -> Iterator[Watched]:
            return iter(self._entries)

    monkeypatch.setattr("tankobox.infrastructure.storage.os.scandir", Listing)


def drop_share(root: Path) -> None:
    """What an unmount leaves behind: an empty folder where the files were."""
    root.rename(root.with_name("dropped"))
    root.mkdir()


def twelve(root: Path) -> None:
    for number in range(12):
        (root / f"{number:02}.cbz").write_bytes(b"x")


@pytest.mark.parametrize("at", ["00.cbz", "05.cbz", "11.cbz"])
def test_a_share_lost_while_a_folder_is_examined_is_not_a_listing(
    root: Path, monkeypatch: pytest.MonkeyPatch, at: str
) -> None:
    twelve(root)
    lost = False

    def lose(name: str) -> None:
        nonlocal lost
        if name == at and not lost:
            drop_share(root)
            lost = True
        if lost:
            # From here on every file seems to have vanished.
            raise FileNotFoundError(errno.ENOENT, "gone")

    watch(monkeypatch, before_stat=lose)
    found: list[DiskFile] = []

    with pytest.raises(StorageUnavailable):
        found.extend(LocalStorage(root).walk())
    assert found == []


@pytest.mark.parametrize("after", [1, 2, 12])
def test_a_share_lost_between_files_is_not_a_listing(root: Path, after: int) -> None:
    twelve(root)
    walk = LocalStorage(root).walk()
    for _ in range(after):
        next(walk)

    drop_share(root)

    with pytest.raises(StorageUnavailable):
        list(walk)


def test_a_share_lost_after_the_last_file_was_examined_is_noticed(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    twelve(root)
    watch(monkeypatch, before_stat=lambda name: drop_share(root) if name == "11.cbz" else None)

    with pytest.raises(StorageUnavailable):
        list(LocalStorage(root).walk())


def with_subfolder(root: Path) -> Path:
    (root / "a.cbz").write_bytes(b"a")
    (root / "sub" / "inner").mkdir(parents=True)
    (root / "sub" / "b.cbz").write_bytes(b"b")
    (root / "sub" / "inner" / "c.cbz").write_bytes(b"c")
    return root / "sub"


def test_a_share_lost_before_a_subfolder_is_listed_is_noticed(root: Path) -> None:
    with_subfolder(root)
    walk = LocalStorage(root).walk()
    assert next(walk).relative_path == "a.cbz"

    drop_share(root)

    with pytest.raises(StorageUnavailable):
        list(walk)


def on_another_device(monkeypatch: pytest.MonkeyPatch, folder: str) -> None:
    """Makes a parent's listing say that ``folder`` in it is a mounted share."""
    real = Watched.stat

    def mounted(entry: Watched, *, follow_symlinks: bool = True) -> os.stat_result:
        status = real(entry, follow_symlinks=follow_symlinks)
        if entry.name != folder:
            return status
        values = list(status[:10])
        values[2] = status.st_dev + 1
        return os.stat_result(values)

    watch(monkeypatch)
    monkeypatch.setattr(Watched, "stat", mounted)


@pytest.mark.parametrize("stray", [False, True], ids=["empty", "stray file"])
def test_a_share_mounted_below_the_root_that_drops_is_noticed(
    root: Path, monkeypatch: pytest.MonkeyPatch, stray: bool
) -> None:
    sub = with_subfolder(root)
    on_another_device(monkeypatch, "sub")
    walk = LocalStorage(root).walk()
    next(walk)

    # What is left is the folder it was mounted on, which is on its parent's device.
    drop_share(sub)
    if stray:
        (sub / "stray.txt").write_bytes(b"x")

    with pytest.raises(StorageUnavailable, match="changed"):
        list(walk)


def test_an_empty_folder_that_only_changed_its_number_is_listed(root: Path) -> None:
    (root / "a.cbz").write_bytes(b"a")
    (root / "empty").mkdir()
    walk = LocalStorage(root).walk()
    next(walk)

    # As on a file system that forgets numbers: the same device, another number.
    (root / "empty").rename(root.parent / "old")
    (root / "empty").mkdir()

    assert list(walk) == []


def test_a_subfolder_replaced_by_one_with_files_is_listed(root: Path) -> None:
    sub = with_subfolder(root)
    walk = LocalStorage(root).walk()
    next(walk)

    sub.rename(root.parent / "old")
    sub.mkdir()
    (sub / "new.cbz").write_bytes(b"n")

    assert paths(walk) == ["sub/new.cbz"]


@pytest.mark.parametrize("swapped", ["sub", "sub/inner"])
def test_a_folder_swapped_for_a_link_is_not_followed(
    root: Path, tmp_path: Path, swapped: str
) -> None:
    with_subfolder(root)
    (tmp_path / "secret" / "inner").mkdir(parents=True)
    (tmp_path / "secret" / "inner" / "s.cbz").write_bytes(b"s")
    walk = LocalStorage(root).walk()
    next(walk)
    if swapped == "sub/inner":
        next(walk)

    # The folder that is about to be listed, or one on the way to it.
    (root / "sub").rename(tmp_path / "old")
    (root / "sub").symlink_to(tmp_path / "secret")

    found: list[DiskFile] = []
    with pytest.raises(StorageUnavailable, match="changed"):
        found.extend(walk)
    assert found == []


def test_a_folder_replaced_while_it_is_listed_is_noticed(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sub = with_subfolder(root)
    listed = 0

    def replace() -> None:
        nonlocal listed
        listed += 1
        if listed == 2:
            drop_share(sub)

    watch(monkeypatch, after_listing=replace)

    with pytest.raises(StorageUnavailable, match="changed"):
        list(LocalStorage(root).walk())


def test_file_numbers_that_never_repeat_do_not_stop_a_walk(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with_subfolder(root)
    (root / "empty").mkdir()
    numbers = itertools.count()
    monkeypatch.setattr("tankobox.infrastructure.storage._number", lambda status: next(numbers))

    assert paths(LocalStorage(root).walk()) == ["a.cbz", "sub/b.cbz", "sub/inner/c.cbz"]


@pytest.mark.parametrize("code", [errno.EBADF, errno.ESTALE, errno.EIO, errno.ENOTCONN])
@pytest.mark.parametrize("files", [1, 3], ids=["a subfolder to read", "the final check"])
def test_a_descriptor_that_stops_working_makes_the_storage_unavailable(
    root: Path, monkeypatch: pytest.MonkeyPatch, code: int, files: int
) -> None:
    with_subfolder(root)
    walk = LocalStorage(root).walk()
    for _ in range(files):
        next(walk)

    def fail(descriptor: int) -> os.stat_result:
        raise OSError(code, os.strerror(code))

    with monkeypatch.context() as patch:
        patch.setattr("tankobox.infrastructure.storage.os.fstat", fail)
        with pytest.raises(StorageUnavailable):
            list(walk)


def test_failing_to_close_the_root_does_not_matter(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (root / "a.cbz").write_bytes(b"a")
    walk = LocalStorage(root).walk()
    next(walk)
    real_close = os.close

    def fail(descriptor: int) -> None:
        real_close(descriptor)
        raise OSError(errno.EBADF, "Bad file descriptor")

    with monkeypatch.context() as patch:
        patch.setattr("tankobox.infrastructure.storage.os.close", fail)
        assert list(walk) == []


@pytest.mark.parametrize("left_behind", [False, True], ids=["new probe", "old probe"])
def test_a_probe_that_a_read_only_folder_keeps_says_read_only(
    root: Path, monkeypatch: pytest.MonkeyPatch, left_behind: bool
) -> None:
    def read_only(self: Path, missing_ok: bool = False) -> None:
        raise OSError(errno.EROFS, "Read-only file system")

    if left_behind:
        (root / f".tankobox-probe-{'0' * 32}").write_bytes(b"")
    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", read_only)
        access = LocalStorage(root).probe_write()

    assert not access.writable
    assert "read-only" in str(access.reason)


def test_a_dropped_share_is_noticed_below_a_folder_it_mirrors(
    root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The folder under the mount point has a subfolder of the same name as one on the share."""
    sub = with_subfolder(root)
    share = {sub.stat().st_ino, (sub / "inner").stat().st_ino}
    mounted = True

    def shown(status: os.stat_result) -> os.stat_result:
        if not (mounted and status.st_ino in share):
            return status
        values = list(status[:10])
        values[2] = status.st_dev + 1
        return os.stat_result(values)

    watch(monkeypatch)
    real_stat, real_fstat, real_lstat = Watched.stat, os.fstat, Path.lstat
    monkeypatch.setattr(
        Watched,
        "stat",
        lambda entry, *, follow_symlinks=True: shown(
            real_stat(entry, follow_symlinks=follow_symlinks)
        ),
    )
    monkeypatch.setattr(os, "fstat", lambda descriptor: shown(real_fstat(descriptor)))
    monkeypatch.setattr(Path, "lstat", lambda path: shown(real_lstat(path)))
    walk = LocalStorage(root).walk()
    assert [next(walk).relative_path, next(walk).relative_path] == ["a.cbz", "sub/b.cbz"]

    mounted = False

    with pytest.raises(StorageUnavailable, match="changed"):
        list(walk)


def test_the_held_root_is_the_same_folder_while_it_stays(root: Path) -> None:
    (root / "a.cbz").write_bytes(b"a")
    with LocalStorage(root).hold_root() as same_root:
        (root / "b.cbz").write_bytes(b"b")

        same_root()


@pytest.mark.parametrize("underneath", [[], ["other.cbz"]], ids=["empty", "with a comic"])
def test_the_held_root_notices_another_folder_in_its_place(
    root: Path, underneath: list[str]
) -> None:
    (root / "a.cbz").write_bytes(b"a")
    with LocalStorage(root).hold_root() as same_root:
        drop_share(root)
        for name in underneath:
            (root / name).write_bytes(b"x")

        with pytest.raises(StorageUnavailable, match="changed"):
            same_root()


def test_a_root_that_is_not_there_cannot_be_held(root: Path) -> None:
    with pytest.raises(StorageUnavailable), LocalStorage(root / "nowhere").hold_root():
        pass


def test_the_held_root_notices_a_link_turned_to_another_folder(root: Path) -> None:
    first, second, link = root / "first", root / "second", root / "linked"
    first.mkdir()
    second.mkdir()
    link.symlink_to(first, target_is_directory=True)
    with LocalStorage(link, within=root).hold_root() as same_root:
        same_root()
        link.unlink()
        link.symlink_to(second, target_is_directory=True)

        with pytest.raises(StorageUnavailable, match="changed"):
            same_root()
