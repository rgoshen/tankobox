"""The scanner. A wrong result here makes comics look lost, or moves progress to another comic."""

import errno
import hashlib
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import unicodedata
from collections.abc import Callable
from datetime import UTC, datetime
from functools import partial
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, event, select, text

from factories import (
    comic_files,
    make_cbz,
    make_folder,
    make_rar5,
    page_image,
)
from tankobox.application import catalog, scan_reading, scanning
from tankobox.application.jobs import Job, JobContext, JobQueue, JobState, JobStopped, Lane
from tankobox.application.libraries import LibraryService, NothingToConfirm
from tankobox.application.ports.comics import AbortedError, MissingToolError, NeedsLocalFile
from tankobox.application.ports.storage import PathOutsideRoot
from tankobox.config import Settings
from tankobox.domain import image_rules
from tankobox.domain.comic import (
    ComicFormat,
    FileStatus,
    LibraryStatus,
    LibraryType,
    Source,
)
from tankobox.domain.search import search_document, sort_keys
from tankobox.infrastructure import archives, image_drawing
from tankobox.infrastructure.archives import open_comic
from tankobox.infrastructure.comicinfo import parse_comicinfo
from tankobox.infrastructure.db import session_factory, upgrade
from tankobox.infrastructure.image_drawing import CoverFiles, PillowDrawing, cover_path
from tankobox.infrastructure.jxl import Jxl
from tankobox.infrastructure.library_folders import LocalLibraryFolders
from tankobox.infrastructure.search_index import SqliteSearchIndex
from tankobox.infrastructure.storage import LocalStorage, storage_for
from tankobox.infrastructure.tables import Comic, ComicField, ComicRead, Library, ReadingProgress
from tankobox.infrastructure.unit_of_work import SqliteUnitOfWork


class Env:
    """A library on disk, its database and a way to scan it."""

    def __init__(self, engine: Engine, tmp_path: Path) -> None:
        self.engine = engine
        self.sessions = session_factory(engine)
        self.queue = JobQueue(SqliteUnitOfWork(self.sessions))
        self.settings = Settings(
            config_dir=tmp_path / "config", libraries_dir=tmp_path / "libraries"
        )
        self.root = self.settings.libraries_dir / "comics"
        self.root.mkdir(parents=True)
        folders = LocalLibraryFolders(self.settings.libraries_dir)
        self.service = LibraryService(SqliteUnitOfWork(self.sessions), self.queue, folders)
        with self.sessions.begin() as session:
            library = Library(name="Comics", type=LibraryType.COMICS, root_path="comics")
            session.add(library)
            session.flush()
            self.library_id = library.id

    def scan(self) -> Job:
        self.queue.enqueue("scan", {"library_id": self.library_id}, Lane.SCAN)
        job = self.queue.claim(Lane.SCAN, "test")
        assert job is not None
        context = JobContext(self.queue, job, threading.Event(), progress_interval=0)
        try:
            scanning.scan_library(
                context,
                job.payload,
                uow=SqliteUnitOfWork(self.sessions),
                covers=CoverFiles(self.settings.config_dir),
                drawing=PillowDrawing(Jxl()),
                open_comic=archives.open_comic,
                parse_comicinfo=parse_comicinfo,
                storages=partial(storage_for, libraries_dir=self.settings.libraries_dir),
            )
        except BaseException:
            self.queue.cancel(job.id)
            raise
        self.queue.finish(job)
        finished = self.queue.get(job.id)
        assert finished is not None
        return finished

    def comics(self) -> dict[str, Comic]:
        with self.sessions() as session:
            return {comic.relative_path: comic for comic in session.scalars(select(Comic))}

    def library(self) -> Library:
        with self.sessions() as session:
            library = session.get(Library, self.library_id)
            assert library is not None
            return library

    def fields(self, path: str) -> dict[str, tuple[str, Source]]:
        comic = self.comics()[path]
        with self.sessions() as session:
            rows = session.scalars(select(ComicField).where(ComicField.comic_id == comic.id))
            return {row.name: (row.value, row.source) for row in rows}

    def read(self, path: str, page: int) -> None:
        with self.sessions.begin() as session:
            session.merge(
                ReadingProgress(
                    comic_id=self.comics()[path].id, last_page=page, last_read_at=datetime.now(UTC)
                )
            )

    def finished(self, path: str) -> None:
        with self.sessions.begin() as session:
            session.add(ComicRead(comic_id=self.comics()[path].id, read_at=datetime.now(UTC)))

    def history(self) -> list[int]:
        with self.sessions() as session:
            return list(session.scalars(select(ComicRead.comic_id)))

    def progress(self) -> dict[int, int]:
        with self.sessions() as session:
            return {row.comic_id: row.last_page for row in session.scalars(select(ReadingProgress))}

    def state(self) -> object:
        """Everything a scan decides, for comparing one way of getting there with another."""
        with self.sessions() as session:
            fields = sorted(
                (row.comic_id, row.name, row.value, row.source)
                for row in session.scalars(select(ComicField))
            )
        comics = {
            comic.id: (path, comic.disk_path, comic.fingerprint, comic.file_status, comic.size)
            for path, comic in self.comics().items()
        }
        library = self.library()
        return comics, fields, self.progress(), library.status, library.pending_missing


@pytest.fixture
def env(engine: Engine, tmp_path: Path) -> Env:
    upgrade(engine)
    return Env(engine, tmp_path)


def book(path: Path, seed: int, pages: int = 3, comicinfo: str | None = None) -> Path:
    """A CBZ whose pages, and so fingerprint, belong to ``seed``."""
    path.parent.mkdir(parents=True, exist_ok=True)
    files = [(f"p{n}.png", page_image(seed * 100 + n)) for n in range(pages)]
    if comicinfo is not None:
        files.append(("ComicInfo.xml", comicinfo.encode()))
    return make_cbz(path, files=files)


def info(**fields: str) -> str:
    return "<ComicInfo>" + "".join(f"<{k}>{v}</{k}>" for k, v in fields.items()) + "</ComicInfo>"


def tree(root: Path) -> dict[str, tuple[int, str]]:
    return {
        str(path.relative_to(root)): (
            path.stat().st_mtime_ns,
            hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else "",
        )
        for path in sorted(root.rglob("*"))
    }


def statuses(env: Env) -> dict[str, FileStatus]:
    return {path: comic.file_status for path, comic in env.comics().items()}


def ids(env: Env) -> dict[str, int]:
    return {path: comic.id for path, comic in env.comics().items()}


def drop_share(root: Path) -> None:
    """What an unmount leaves behind: an empty folder where the files were."""
    root.rename(root.with_name("dropped"))
    root.mkdir()


@pytest.fixture
def spy_open(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    opened: list[str] = []

    def record(source: Any, limits: Any = None) -> Any:
        opened.append(source.name)
        return open_comic(source, limits)

    monkeypatch.setattr(archives, "open_comic", record)
    return opened


# What a scan reads


def test_a_new_comic_is_added_with_its_metadata_and_cover(env: Env) -> None:
    book(env.root / "Saga" / "Saga 002.cbz", 1, comicinfo=info(Publisher="Image", Number="2"))

    job = env.scan()

    assert job.state is JobState.DONE
    (comic,) = env.comics().values()
    assert (comic.relative_path, comic.format, comic.page_count) == (
        "Saga/Saga 002.cbz",
        ComicFormat.CBZ,
        3,
    )
    assert comic.file_status is FileStatus.PRESENT
    assert comic.fingerprint is not None
    assert (comic.series_sort, comic.number_sort, comic.volume_sort) == ("saga", 2, float("inf"))
    assert (comic.size, comic.mtime_ns) == (
        (env.root / "Saga" / "Saga 002.cbz").stat().st_size,
        (env.root / "Saga" / "Saga 002.cbz").stat().st_mtime_ns,
    )
    assert env.fields("Saga/Saga 002.cbz") == {
        "Series": ("Saga", Source.FILENAME),
        "Number": ("2", Source.FILE),
        "Publisher": ("Image", Source.FILE),
    }
    assert cover_path(env.settings.config_dir, comic.fingerprint).is_file()


def test_a_scan_changes_no_library_files(env: Env) -> None:
    book(env.root / "a.cbz", 1)
    make_folder(env.root / "folder")
    (env.root / "bad.cbz").write_bytes(b"junk")
    before = tree(env.root)

    env.scan()

    assert tree(env.root) == before


def test_scan_makes_covers_in_one_open(env: Env, spy_open: list[str]) -> None:
    for number in range(8):
        book(env.root / f"{number}.cbz", number)

    env.scan()

    assert sorted(spy_open) == [f"{number}.cbz" for number in range(8)]
    for comic in env.comics().values():
        assert comic.fingerprint is not None
        assert cover_path(env.settings.config_dir, comic.fingerprint).is_file()


def test_a_second_scan_opens_nothing_and_asks_the_database_little(
    env: Env, spy_open: list[str]
) -> None:
    statements: list[str] = []
    event.listen(env.engine, "before_cursor_execute", lambda *args: statements.append(args[2]))

    def second_scan() -> int:
        env.scan()
        spy_open.clear()
        statements.clear()
        env.scan()
        assert spy_open == []
        return len(statements)

    book(env.root / "0.cbz", 0)
    few = second_scan()
    for number in range(1, 40):
        book(env.root / f"{number}.cbz", number)

    assert second_scan() == few < 30


@pytest.mark.parametrize("problem", ["full disk", "bad page"])
def test_failed_cover_leaves_the_comic_present(
    env: Env, monkeypatch: pytest.MonkeyPatch, problem: str
) -> None:
    if problem == "full disk":

        def full(*args: object) -> Path:
            raise OSError(errno.ENOSPC, "No space left on device")

        monkeypatch.setattr(image_drawing, "save_cover", full)
        book(env.root / "a.cbz", 1)
    else:
        make_cbz(env.root / "a.cbz", files=[("p1.png", b"not an image")])

    job = env.scan()

    assert job.state is JobState.DONE
    assert statuses(env) == {"a.cbz": FileStatus.PRESENT}


def test_bad_file_does_not_stop_the_scan(env: Env) -> None:
    (env.root / "bad.cbz").write_bytes(b"junk")
    for number in range(3):
        book(env.root / f"{number}.cbz", number)

    job = env.scan()

    assert job.state is JobState.DONE_WITH_ERRORS
    ((item, reason),) = env.queue.failures(job.id)
    assert item == "bad.cbz"
    assert str(env.root) not in reason
    bad = env.comics()["bad.cbz"]
    assert (bad.file_status, bad.fingerprint) == (FileStatus.UNREADABLE, None)
    assert bad.status_reason == reason
    assert env.fields("bad.cbz")["Series"] == ("bad", Source.FILENAME)
    assert list(statuses(env).values()).count(FileStatus.PRESENT) == 3


def test_a_damaged_comicinfo_is_reported_and_the_comic_still_read(env: Env) -> None:
    book(env.root / "a.cbz", 1, comicinfo="<ComicInfo")

    job = env.scan()

    assert job.state is JobState.DONE_WITH_ERRORS
    assert statuses(env) == {"a.cbz": FileStatus.PRESENT}
    assert env.queue.failures(job.id)[0][0] == "a.cbz"


def test_image_folder_rules(env: Env) -> None:
    make_folder(env.root / "three", pages=3)
    make_folder(env.root / "two", pages=2)
    make_folder(env.root / "covered", files=[("cover.jpg", page_image(1))])
    for number in range(3):
        (env.root / "covered" / f"extra{number}.jpg").write_bytes(page_image(number))
    book(env.root / "covered" / "x.cbz", 2)
    make_folder(env.root / "series", pages=3)
    make_folder(env.root / "series" / "ch1", files=comic_files(4))
    make_folder(env.root / "series" / "ch2", files=comic_files(5))
    for number in range(3):
        (env.root / f"loose{number}.jpg").write_bytes(page_image(number))

    env.scan()

    assert sorted(env.comics()) == ["covered/x.cbz", "series/ch1", "series/ch2", "three"]
    assert env.comics()["three"].format is ComicFormat.FOLDER
    assert env.comics()["three"].page_count == 3


@pytest.mark.parametrize("change", ["replaced", "added", "comicinfo"])
def test_a_changed_image_folder_is_read_again(env: Env, change: str) -> None:
    folder = make_folder(env.root / "book", pages=3)
    env.scan()
    before = env.comics()["book"]
    old = (folder / "p1.png").stat()

    if change == "replaced":
        # The same size and an older time, which a newest-time signature would miss.
        data = bytearray(page_image(0))
        data[-5] ^= 1
        (folder / "p1.png").write_bytes(data)
        os.utime(folder / "p1.png", ns=(old.st_atime_ns, old.st_mtime_ns - 1))
    elif change == "added":
        (folder / "p4.png").write_bytes(page_image(3))
    else:
        (folder / "ComicInfo.xml").write_text(info(Publisher="Image"))
    env.scan()

    after = env.comics()["book"]
    assert after.id == before.id
    assert (after.size, after.mtime_ns) != (before.size, before.mtime_ns)


def test_ignored_folders_and_links(env: Env, tmp_path: Path) -> None:
    outside = tmp_path / "outside"
    book(outside / "secret.cbz", 9)
    book(env.root / "a.cbz", 1)
    for hidden in (".tankobox-trash", ".hidden", "@eaDir"):
        book(env.root / hidden / "b.cbz", 2)
    (env.root / "link").symlink_to(outside)
    (env.root / "link.cbz").symlink_to(outside / "secret.cbz")

    env.scan()

    assert list(env.comics()) == ["a.cbz"]


def test_two_spellings_of_one_name_are_reported(env: Env) -> None:
    composed = unicodedata.normalize("NFC", "が")
    for folder in (composed, unicodedata.normalize("NFD", composed)):
        (env.root / folder).mkdir(exist_ok=True)
    if len(list(env.root.iterdir())) == 1:
        pytest.skip("this file system takes both spellings for one name")
    for number, folder in enumerate(sorted(env.root.iterdir())):
        book(folder / "a.cbz", number)

    job = env.scan()

    assert job.state is JobState.DONE_WITH_ERRORS
    assert len(env.comics()) == 1
    env.scan()
    assert list(statuses(env).values()) == [FileStatus.PRESENT]


# Moves


def test_moved_comic_keeps_progress(env: Env) -> None:
    book(env.root / "Saga 001.cbz", 1)
    env.scan()
    env.read("Saga 001.cbz", 2)
    env.finished("Saga 001.cbz")
    (before,) = env.comics().values()

    (env.root / "Image").mkdir()
    (env.root / "Saga 001.cbz").rename(env.root / "Image" / "Paper Girls 007.cbz")
    job = env.scan()

    assert job.state is JobState.DONE
    (after,) = env.comics().values()
    assert env.history() == [after.id]
    assert (after.id, after.relative_path, after.disk_path) == (
        before.id,
        "Image/Paper Girls 007.cbz",
        "Image/Paper Girls 007.cbz",
    )
    assert env.progress() == {before.id: 2}
    # What came from the old name is gone, and the new name is read.
    assert env.fields(after.relative_path) == {
        "Series": ("Paper Girls", Source.FILENAME),
        "Number": ("7", Source.FILENAME),
    }
    assert after.series_sort == "paper girls"


def test_a_move_keeps_edits_and_drops_only_filename_values(env: Env) -> None:
    book(env.root / "Saga 001 (2012).cbz", 1, comicinfo=info(Publisher="Image"))
    env.scan()
    (comic,) = env.comics().values()
    with env.sessions.begin() as session:
        session.merge(
            ComicField(
                comic_id=comic.id, name="Number", value="one", source=Source.USER, locked=True
            )
        )

    (env.root / "Saga 001 (2012).cbz").rename(env.root / "Other.cbz")
    env.scan()

    assert env.fields("Other.cbz") == {
        "Series": ("Other", Source.FILENAME),
        "Number": ("one", Source.USER),
        "Publisher": ("Image", Source.FILE),
    }


def test_renumbering_files_keeps_each_comic_with_its_pages(env: Env) -> None:
    book(env.root / "01.cbz", 1)
    book(env.root / "02.cbz", 2)
    env.scan()
    first, second = ids(env)["01.cbz"], ids(env)["02.cbz"]
    env.read("01.cbz", 1)
    env.read("02.cbz", 2)

    (env.root / "02.cbz").rename(env.root / "03.cbz")
    (env.root / "01.cbz").rename(env.root / "02.cbz")
    job = env.scan()

    assert job.state is JobState.DONE
    assert ids(env) == {"02.cbz": first, "03.cbz": second}
    assert env.progress() == {first: 1, second: 2}


def test_swapping_two_names_swaps_the_comics(env: Env) -> None:
    book(env.root / "a.cbz", 1, pages=3)
    book(env.root / "b.cbz", 2, pages=4)
    env.scan()
    before = ids(env)

    (env.root / "a.cbz").rename(env.root / "t")
    (env.root / "b.cbz").rename(env.root / "a.cbz")
    (env.root / "t").rename(env.root / "b.cbz")
    env.scan()

    assert ids(env) == {"a.cbz": before["b.cbz"], "b.cbz": before["a.cbz"]}
    assert {path: c.page_count for path, c in env.comics().items()} == {"a.cbz": 4, "b.cbz": 3}
    assert set(statuses(env).values()) == {FileStatus.PRESENT}


def test_a_comic_renamed_over_another_takes_the_path(env: Env) -> None:
    book(env.root / "01.cbz", 1)
    book(env.root / "02.cbz", 2)
    env.scan()
    first, second = ids(env)["01.cbz"], ids(env)["02.cbz"]
    env.read("01.cbz", 1)
    env.read("02.cbz", 2)

    (env.root / "02.cbz").replace(env.root / "01.cbz")
    env.scan()

    comics = {comic.id: comic for comic in env.comics().values()}
    assert comics[second].relative_path == "01.cbz"
    assert comics[second].file_status is FileStatus.PRESENT
    assert comics[first].file_status is FileStatus.MISSING
    # It must not point at the other comic's file.
    assert comics[first].disk_path != "01.cbz"
    assert env.progress() == {first: 1, second: 2}

    # The one that was overwritten is found again if its file comes back.
    book(env.root / "back.cbz", 1)
    env.scan()

    assert ids(env) == {"01.cbz": second, "back.cbz": first}
    assert set(statuses(env).values()) == {FileStatus.PRESENT}


def test_a_changed_file_with_no_match_keeps_its_id(env: Env) -> None:
    book(env.root / "a.cbz", 1)
    env.scan()
    env.read("a.cbz", 2)
    before = env.comics()["a.cbz"]

    book(env.root / "a.cbz", 5, pages=4)
    env.scan()

    after = env.comics()["a.cbz"]
    assert (after.id, after.page_count) == (before.id, 4)
    assert after.fingerprint != before.fingerprint
    assert env.progress() == {before.id: 2}


def test_an_identical_copy_is_a_new_comic(env: Env) -> None:
    book(env.root / "a.cbz", 1)
    env.scan()

    shutil.copy(env.root / "a.cbz", env.root / "b.cbz")
    env.scan()

    assert len(set(ids(env).values())) == 2
    assert set(statuses(env).values()) == {FileStatus.PRESENT}


def test_nfd_and_nfc_names_are_one_comic(env: Env) -> None:
    composed = unicodedata.normalize("NFC", "が.cbz")
    decomposed = unicodedata.normalize("NFD", composed)
    book(env.root / composed, 1)
    env.scan()
    (before,) = env.comics().values()

    (env.root / composed).rename(env.root / "t")
    (env.root / "t").rename(env.root / decomposed)
    assert [path.name for path in env.root.iterdir()] == [decomposed]
    job = env.scan()

    assert job.state is JobState.DONE
    (after,) = env.comics().values()
    assert (after.id, after.file_status) == (before.id, FileStatus.PRESENT)
    assert (after.relative_path, after.disk_path) == (composed, decomposed)
    source = LocalStorage(env.root).source(after.disk_path)
    with open_comic(source) as comic:
        assert comic.read_page(0)


def test_renaming_a_large_folder_asks_nothing(env: Env) -> None:
    for number in range(30):
        book(env.root / "old" / f"{number:02}.cbz", number)
    env.scan()
    before = {path.removeprefix("old/"): number for path, number in ids(env).items()}

    (env.root / "old").rename(env.root / "new")
    env.scan()

    assert {path.removeprefix("new/"): number for path, number in ids(env).items()} == before
    assert env.library().pending_missing == 0
    assert set(statuses(env).values()) == {FileStatus.PRESENT}


# Several comics with the same pages


def copies(env: Env, *names: str) -> None:
    """The first name is a book, and the others copies of it, all scanned."""
    book(env.root / names[0], 1)
    for name in names[1:]:
        shutil.copy(env.root / names[0], env.root / name)
    env.scan()


def test_the_comic_that_left_in_this_scan_is_the_one_that_moved(env: Env) -> None:
    """a is copied to b, the copy read, a deleted, and b renamed to c."""
    copies(env, "a.cbz")
    shutil.copy(env.root / "a.cbz", env.root / "b.cbz")
    env.scan()
    env.read("b.cbz", 2)
    older, newer = ids(env)["a.cbz"], ids(env)["b.cbz"]
    (env.root / "a.cbz").unlink()
    env.scan()

    (env.root / "b.cbz").rename(env.root / "c.cbz")
    env.scan()

    assert ids(env) == {"a.cbz": older, "c.cbz": newer}
    assert statuses(env) == {"a.cbz": FileStatus.MISSING, "c.cbz": FileStatus.PRESENT}
    assert env.progress() == {newer: 2}


def test_two_comics_that_left_together_are_no_move(env: Env) -> None:
    copies(env, "a.cbz", "b.cbz")
    before = set(ids(env).values())
    (env.root / "a.cbz").rename(env.root / "c.cbz")
    (env.root / "b.cbz").unlink()

    env.scan()

    assert ids(env)["c.cbz"] not in before
    assert statuses(env) == {
        "a.cbz": FileStatus.MISSING,
        "b.cbz": FileStatus.MISSING,
        "c.cbz": FileStatus.PRESENT,
    }


def test_two_comics_missing_from_before_are_no_move(env: Env) -> None:
    copies(env, "a.cbz", "b.cbz")
    book(env.root / "other.cbz", 2)
    before = set(ids(env).values())
    (env.root / "a.cbz").unlink()
    (env.root / "b.cbz").unlink()
    env.scan()

    book(env.root / "c.cbz", 1)
    env.scan()

    assert ids(env)["c.cbz"] not in before


def test_a_comic_waiting_to_be_confirmed_has_left_in_this_scan(env: Env) -> None:
    thirty(env)
    shutil.copy(env.root / "00.cbz", env.root / "copy.cbz")
    env.scan()
    copy = ids(env)["copy.cbz"]
    (env.root / "00.cbz").unlink()
    env.scan()
    (env.root / "copy.cbz").rename(env.root.parent / "kept")
    for number in range(1, 12):
        (env.root / f"{number:02}.cbz").unlink()
    env.scan()
    assert env.library().pending_missing == 12

    (env.root.parent / "kept").rename(env.root / "new.cbz")
    env.scan()

    assert ids(env)["new.cbz"] == copy


def test_a_move_that_cannot_be_read_yet_is_still_preferred_later(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """b is renamed to c while an older copy is missing, and c fails to read once."""
    copies(env, "a.cbz", "b.cbz")
    book(env.root / "other.cbz", 2)
    env.read("b.cbz", 2)
    moved = ids(env)["b.cbz"]
    (env.root / "a.cbz").unlink()
    env.scan()

    (env.root / "b.cbz").rename(env.root / "c.cbz")
    with monkeypatch.context() as patch:
        fail_on(patch, "c.cbz", PermissionError(errno.EACCES, "Permission denied"))
        env.scan()
    env.scan()

    assert ids(env)["c.cbz"] == moved
    assert env.progress() == {moved: 2}


# Partial copies


def cbr(path: Path) -> Path:
    return make_rar5(path, pages=4)


@pytest.mark.parametrize("make", [lambda path: book(path, 1), cbr], ids=["cbz", "cbr"])
def test_partly_copied_file_recovers(
    env: Env, make: Callable[[Path], Path], tmp_path: Path
) -> None:
    whole = make(tmp_path / "whole").read_bytes()
    path = env.root / "a.cbz"
    path.write_bytes(whole[: len(whole) * 2 // 3])

    job = env.scan()

    assert job.state is JobState.DONE_WITH_ERRORS
    before = env.comics()["a.cbz"]
    assert before.file_status is FileStatus.UNREADABLE

    path.write_bytes(whole)
    assert env.scan().state is JobState.DONE

    after = env.comics()["a.cbz"]
    assert (after.id, after.file_status, after.status_reason) == (
        before.id,
        FileStatus.PRESENT,
        None,
    )


def test_an_unchanged_unreadable_file_is_read_again(env: Env, spy_open: list[str]) -> None:
    (env.root / "bad.cbz").write_bytes(b"junk")
    env.scan()

    job = env.scan()

    assert spy_open == ["bad.cbz", "bad.cbz"]
    assert job.state is JobState.DONE_WITH_ERRORS


def test_a_comic_that_becomes_damaged_keeps_everything(env: Env) -> None:
    book(env.root / "a.cbz", 1, comicinfo=info(Publisher="Image"))
    env.scan()
    env.read("a.cbz", 2)
    before = env.comics()["a.cbz"]
    fields = env.fields("a.cbz")
    whole = (env.root / "a.cbz").read_bytes()

    (env.root / "a.cbz").write_bytes(whole[:200])
    env.scan()

    after = env.comics()["a.cbz"]
    assert after.file_status is FileStatus.UNREADABLE
    assert after.status_reason
    assert (after.id, after.fingerprint, after.page_count) == (
        before.id,
        before.fingerprint,
        before.page_count,
    )
    assert env.fields("a.cbz") == fields
    assert env.progress() == {before.id: 2}


def test_a_copy_still_arriving_at_the_old_name_does_not_take_the_progress(env: Env) -> None:
    """02 is renamed to 03, and a new 02 is still being copied when the scan runs."""
    book(env.root / "02.cbz", 2)
    env.scan()
    env.read("02.cbz", 2)
    original = ids(env)["02.cbz"]
    (env.root / "02.cbz").rename(env.root / "03.cbz")
    arriving = book(env.root.parent / "arriving.cbz", 7).read_bytes()
    (env.root / "02.cbz").write_bytes(arriving[:100])

    env.scan()
    # Still arriving an hour later.
    (env.root / "02.cbz").write_bytes(arriving[:200])
    env.scan()
    (env.root / "02.cbz").write_bytes(arriving)
    env.scan()

    assert ids(env)["03.cbz"] == original
    assert ids(env)["02.cbz"] != original
    assert env.progress() == {original: 2}


def test_a_file_that_stays_damaged_does_not_hold_up_a_good_copy(env: Env) -> None:
    book(env.root / "a.cbz", 1)
    env.scan()
    shutil.copy(env.root / "a.cbz", env.root / "good.cbz")
    (env.root / "a.cbz").write_bytes(b"junk")

    env.scan()
    env.scan()

    assert statuses(env) == {"a.cbz": FileStatus.UNREADABLE, "good.cbz": FileStatus.PRESENT}


def test_a_comic_moved_by_copying_keeps_its_progress(env: Env) -> None:
    """A move to another disk is a copy, then a delete, and a scan can see it half done."""
    book(env.root / "a.cbz", 1)
    env.scan()
    env.read("a.cbz", 2)
    original = ids(env)["a.cbz"]
    whole = (env.root / "a.cbz").read_bytes()
    (env.root / "b.cbz").write_bytes(whole[:100])
    env.scan()

    (env.root / "b.cbz").write_bytes(whole)
    (env.root / "a.cbz").unlink()
    env.scan()

    assert ids(env) == {"b.cbz": original}
    assert statuses(env) == {"b.cbz": FileStatus.PRESENT}
    assert env.progress() == {original: 2}


# Failures that say nothing about the comic


def fail_on(monkeypatch: pytest.MonkeyPatch, name: str, error: Exception) -> None:
    def failing(source: Any, limits: Any = None) -> Any:
        if source.name == name:
            raise error
        return open_comic(source, limits)

    monkeypatch.setattr(archives, "open_comic", failing)


@pytest.mark.parametrize(
    "error",
    [
        PermissionError(errno.EACCES, "Permission denied", "/secret/place"),
        FileNotFoundError(errno.ENOENT, "No such file", "/secret/place"),
        MissingToolError("unar is not installed"),
        NeedsLocalFile("a RAR file can only be read from a local copy"),
        PathOutsideRoot("/secret/place"),
        RuntimeError("a fault of ours at /secret/place"),
    ],
    ids=["permission", "vanished", "no tool", "needs a copy", "leads outside", "our fault"],
)
def test_a_file_that_cannot_be_read_keeps_its_record(
    env: Env, monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    book(env.root / "a.cbz", 1)
    book(env.root / "b.cbz", 2)
    env.scan()
    before = env.state()
    book(env.root / "a.cbz", 3, pages=4)
    book(env.root / "new.cbz", 4)
    fail_on(monkeypatch, "a.cbz", error)

    job = env.scan()

    assert job.state is JobState.DONE_WITH_ERRORS
    ((item, reason),) = env.queue.failures(job.id)
    assert item == "a.cbz"
    assert "/" not in reason
    comics = env.comics()
    assert comics["a.cbz"].file_status is FileStatus.PRESENT
    assert comics["a.cbz"].page_count == 3
    assert "new.cbz" in comics
    assert env.library().status is LibraryStatus.ONLINE
    assert before != env.state()


@pytest.mark.parametrize(
    "error",
    [OSError(errno.EIO, "I/O error"), FileNotFoundError(errno.ENOENT, "gone")],
    ids=["io error", "files gone"],
)
def test_share_lost_mid_scan_marks_nothing_missing(
    env: Env, monkeypatch: pytest.MonkeyPatch, error: OSError
) -> None:
    for number in range(5):
        book(env.root / f"{number}.cbz", number)
    env.scan()
    (env.root / "0.cbz").unlink()
    for number in range(5, 12):
        book(env.root / f"{number}.cbz", number)

    def lost(source: Any, limits: Any = None) -> Any:
        if env.root.exists() and any(env.root.iterdir()):
            drop_share(env.root)
        raise error

    monkeypatch.setattr(archives, "open_comic", lost)
    job = env.scan()

    assert env.library().status is LibraryStatus.OFFLINE
    assert FileStatus.MISSING not in statuses(env).values()
    assert env.library().pending_missing == 0
    assert len(env.comics()) == 5
    assert job.state is JobState.DONE_WITH_ERRORS
    # It stops there, without reporting every file as broken.
    assert [item for item, _ in env.queue.failures(job.id)] == ["Comics"]


def test_a_share_lost_that_looks_like_damage_records_none(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    book(env.root / "a.cbz", 1)
    env.scan()
    book(env.root / "b.cbz", 2)

    def lost(source: Any, limits: Any = None) -> Any:
        drop_share(env.root)
        raise scan_reading.UnreadableComic("the ZIP file is damaged")

    monkeypatch.setattr(archives, "open_comic", lost)
    env.scan()

    assert env.library().status is LibraryStatus.OFFLINE
    assert statuses(env) == {"a.cbz": FileStatus.PRESENT}


def test_a_share_lost_after_reading_marks_nothing_missing(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    book(env.root / "a.cbz", 1)
    book(env.root / "b.cbz", 2)
    env.scan()
    (env.root / "a.cbz").unlink()
    book(env.root / "c.cbz", 3)
    real = image_drawing.save_cover

    def last_thing(*args: Any) -> Path:
        path = real(*args)
        drop_share(env.root)
        return path

    monkeypatch.setattr(image_drawing, "save_cover", last_thing)
    env.scan()

    assert env.library().status is LibraryStatus.OFFLINE
    assert FileStatus.MISSING not in statuses(env).values()


def test_a_share_lost_that_uncovers_other_comics_marks_nothing_missing(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    book(env.root / "a.cbz", 1)
    book(env.root / "b.cbz", 2)
    env.scan()
    (env.root / "a.cbz").unlink()
    book(env.root / "c.cbz", 3)
    real = image_drawing.save_cover

    def last_thing(*args: Any) -> Path:
        path = real(*args)
        # The folder under the mount point has a comic of its own.
        drop_share(env.root)
        book(env.root / "under.cbz", 4)
        return path

    monkeypatch.setattr(image_drawing, "save_cover", last_thing)
    env.scan()

    assert env.library().status is LibraryStatus.OFFLINE
    assert statuses(env) == {"a.cbz": FileStatus.PRESENT, "b.cbz": FileStatus.PRESENT}


def test_a_share_lost_before_a_read_replaces_no_comic_with_what_it_uncovers(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    book(env.root / "a.cbz", 1)
    env.scan()
    env.read("a.cbz", 1)
    before = env.comics()["a.cbz"]
    book(env.root / "a.cbz", 2, pages=4)

    def uncovered(source: Any, limits: Any = None) -> Any:
        drop_share(env.root)
        book(env.root / "a.cbz", 3, pages=5)
        return open_comic(source, limits)

    monkeypatch.setattr(archives, "open_comic", uncovered)
    env.scan()

    assert env.library().status is LibraryStatus.OFFLINE
    assert env.comics()["a.cbz"].fingerprint == before.fingerprint


def test_one_file_that_goes_while_it_is_read_is_not_recorded_as_damaged(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    book(env.root / "a.cbz", 1)
    env.scan()
    book(env.root / "b.cbz", 2)

    def gone(source: Any, limits: Any = None) -> Any:
        (env.root / "b.cbz").unlink()
        raise scan_reading.UnreadableComic("the ZIP file is damaged")

    monkeypatch.setattr(archives, "open_comic", gone)
    env.scan()

    assert env.library().status is LibraryStatus.ONLINE
    assert statuses(env) == {"a.cbz": FileStatus.PRESENT}


@pytest.mark.parametrize("left", ["no files", "another folder"])
def test_a_read_that_fails_once_the_files_have_gone_stops_the_scan_at_once(
    env: Env, monkeypatch: pytest.MonkeyPatch, left: str
) -> None:
    book(env.root / "a.cbz", 1)
    env.scan()
    book(env.root / "b.cbz", 2)

    def lost(source: Any, limits: Any = None) -> Any:
        if left == "no files":
            # The folder itself stays.
            for path in env.root.iterdir():
                path.unlink()
        else:
            drop_share(env.root)
            book(env.root / "under.cbz", 3)
        raise OSError(errno.EIO, "I/O error")

    monkeypatch.setattr(archives, "open_comic", lost)
    job = env.scan()

    assert env.library().status is LibraryStatus.OFFLINE
    assert statuses(env) == {"a.cbz": FileStatus.PRESENT}
    # Without reporting the file that failed as broken.
    assert [item for item, _ in env.queue.failures(job.id)] == ["Comics"]


def linked_root(env: Env) -> Path:
    """Makes the library's folder a link to a folder beside it, and returns that folder."""
    first = env.root.with_name("first")
    env.root.rename(first)
    env.root.symlink_to(first, target_is_directory=True)
    return first


def test_a_linked_root_turned_elsewhere_during_a_read_changes_no_comic(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = linked_root(env)
    book(first / "a.cbz", 1)
    env.scan()
    before = env.comics()["a.cbz"].fingerprint
    book(first / "a.cbz", 2, pages=4)
    second = first.with_name("second")
    book(second / "a.cbz", 3, pages=5)

    def turned(source: Any, limits: Any = None) -> Any:
        env.root.unlink()
        env.root.symlink_to(second, target_is_directory=True)
        return open_comic(source, limits)

    monkeypatch.setattr(archives, "open_comic", turned)
    env.scan()

    assert env.library().status is LibraryStatus.OFFLINE
    assert env.comics()["a.cbz"].fingerprint == before


@pytest.mark.parametrize("gone", ["emptied", "away"])
def test_the_whole_libraries_folder_as_a_library_goes_offline_and_marks_nothing(
    env: Env, gone: str
) -> None:
    whole = env.settings.libraries_dir
    with env.sessions.begin() as session:
        library = session.get(Library, env.library_id)
        assert library is not None
        library.root_path = ""
    env.root.rmdir()
    book(whole / "Invented 001.cbz", 1)
    env.scan()
    assert statuses(env) == {"Invented 001.cbz": FileStatus.PRESENT}

    if gone == "emptied":
        drop_share(whole)
        # What a Mac leaves in a folder it has shown is not a sign that the comics are there.
        (whole / ".DS_Store").write_bytes(b"x")
    else:
        whole.rename(whole.with_name("away"))
    env.scan()

    assert env.library().status is LibraryStatus.OFFLINE
    assert statuses(env) == {"Invented 001.cbz": FileStatus.PRESENT}


@pytest.mark.parametrize("gone", ["emptied", "removed"])
def test_an_unreachable_library_is_offline_and_recovers(env: Env, gone: str) -> None:
    book(env.root / "a.cbz", 1)
    env.scan()
    before = ids(env)

    env.root.rename(env.root.with_name("away"))
    if gone == "emptied":
        env.root.mkdir()
    job = env.scan()

    assert env.library().status is LibraryStatus.OFFLINE
    assert statuses(env) == {"a.cbz": FileStatus.PRESENT}
    ((item, reason),) = env.queue.failures(job.id)
    assert item == "Comics"
    assert str(env.root.parent) not in reason

    if gone == "emptied":
        env.root.rmdir()
    env.root.with_name("away").rename(env.root)
    env.scan()

    assert env.library().status is LibraryStatus.ONLINE
    assert ids(env) == before


def test_returning_comic_becomes_present_again(env: Env, tmp_path: Path) -> None:
    book(env.root / "a.cbz", 1)
    book(env.root / "b.cbz", 2)
    env.scan()
    env.read("a.cbz", 1)
    before = ids(env)

    (env.root / "a.cbz").rename(tmp_path / "away.cbz")
    env.scan()
    assert statuses(env)["a.cbz"] is FileStatus.MISSING

    (tmp_path / "away.cbz").rename(env.root / "a.cbz")
    env.scan()

    assert statuses(env)["a.cbz"] is FileStatus.PRESENT
    assert ids(env) == before
    assert env.progress() == {before["a.cbz"]: 1}


def test_a_missing_comic_is_found_under_another_name(env: Env, tmp_path: Path) -> None:
    book(env.root / "a.cbz", 1)
    book(env.root / "b.cbz", 2)
    env.scan()
    original = ids(env)["a.cbz"]
    (env.root / "a.cbz").rename(tmp_path / "away.cbz")
    env.scan()

    (tmp_path / "away.cbz").rename(env.root / "z.cbz")
    env.scan()

    assert ids(env)["z.cbz"] == original
    assert statuses(env)["z.cbz"] is FileStatus.PRESENT


@pytest.mark.parametrize("known", ["a\udcff.cbz", "clash"])
def test_a_known_comic_the_walk_cannot_list_is_not_missing(
    env: Env, monkeypatch: pytest.MonkeyPatch, known: str
) -> None:
    book(env.root / "a.cbz", 1)
    book(env.root / "sub" / "b.cbz", 2)
    env.scan()
    real = LocalStorage.walk

    def walk(storage: LocalStorage, skipped: Any = None) -> Any:
        for file in real(storage, skipped):
            if file.relative_path != "sub/b.cbz":
                yield file
        skipped(scanning.Skipped("sub", "Its name is not valid UTF-8. Rename it."))

    monkeypatch.setattr(LocalStorage, "walk", walk)
    job = env.scan()

    assert statuses(env)["sub/b.cbz"] is FileStatus.PRESENT
    assert env.queue.failures(job.id) == [("sub", "Its name is not valid UTF-8. Rename it.")]


def test_a_scan_that_could_not_list_every_comic_does_not_settle(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    book(env.root / "a.cbz", 1)
    book(env.root / "sub" / "b.cbz", 2)
    env.scan()
    real = LocalStorage.walk

    def walk(storage: LocalStorage, skipped: Any = None) -> Any:
        for file in real(storage, skipped):
            if file.relative_path != "sub/b.cbz":
                yield file
        skipped(scanning.Skipped("sub", "Its name is not valid UTF-8. Rename it."))

    monkeypatch.setattr(LocalStorage, "walk", walk)
    just_moved(env, env.root)

    env.scan()

    # The comic the listing could not show keeps the library from settling: once its
    # folder can be listed again, its record must not quietly take another's pages.
    assert statuses(env)["sub/b.cbz"] is FileStatus.PRESENT
    assert env.library().just_moved


# Comics that wait for files that could not be read


def numbered(env: Env, *numbers: int) -> list[int]:
    """Comics ``01.cbz`` and so on, each read to the page of its number, and their ids."""
    for number in numbers:
        book(env.root / f"{number:02}.cbz", number)
    env.scan()
    for number in numbers:
        env.read(f"{number:02}.cbz", number)
    return [ids(env)[f"{number:02}.cbz"] for number in numbers]


def shift(env: Env, *numbers: int) -> None:
    """Renames each to the next number, as when an issue is inserted before them."""
    for number in sorted(numbers, reverse=True):
        (env.root / f"{number:02}.cbz").rename(env.root / f"{number + 1:02}.cbz")


def content(env: Env, seed: int) -> bytes:
    return book(env.root.parent / f"{seed}.cbz", seed).read_bytes()


def assert_shifted(env: Env, originals: list[int]) -> None:
    paths = [f"{number:02}.cbz" for number in range(2, 2 + len(originals))]
    assert [ids(env)[path] for path in paths] == originals
    assert env.progress() == dict(zip(originals, range(1, 1 + len(originals)), strict=True))


def test_a_renamed_chain_is_followed_while_a_new_file_is_arriving(env: Env) -> None:
    originals = numbered(env, 1, 2)
    shift(env, 1, 2)
    arriving = content(env, 7)
    (env.root / "01.cbz").write_bytes(arriving[:100])

    env.scan()
    (env.root / "01.cbz").write_bytes(arriving)
    env.scan()

    assert_shifted(env, originals)


def test_a_renamed_chain_waits_together_for_one_failed_read(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    originals = numbered(env, 1, 2, 3)
    shift(env, 1, 2, 3)
    book(env.root / "01.cbz", 9)
    with monkeypatch.context() as patch:
        fail_on(patch, "01.cbz", PermissionError(errno.EACCES, "Permission denied"))
        env.scan()

    env.scan()

    assert_shifted(env, originals)


def test_a_path_taken_by_another_comic_waits_for_a_file_that_fails_once(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """a is renamed to b and another comic put at a, and b cannot be read just then."""
    book(env.root / "a.cbz", 1)
    env.scan()
    env.read("a.cbz", 2)
    original = ids(env)["a.cbz"]
    (env.root / "a.cbz").rename(env.root / "b.cbz")
    book(env.root / "a.cbz", 9)
    with monkeypatch.context() as patch:
        fail_on(patch, "b.cbz", PermissionError(errno.EACCES, "Permission denied"))
        job = env.scan()
    assert job.state is JobState.DONE_WITH_ERRORS

    env.scan()

    assert ids(env)["b.cbz"] == original
    assert ids(env)["a.cbz"] != original
    assert env.progress() == {original: 2}


@pytest.mark.parametrize("cancelled", [False, True], ids=["finished", "stopped part way"])
def test_a_path_taken_by_another_comic_waits_for_an_arriving_file(
    env: Env, monkeypatch: pytest.MonkeyPatch, cancelled: bool
) -> None:
    book(env.root / "a.cbz", 1)
    env.scan()
    env.read("a.cbz", 2)
    original = ids(env)["a.cbz"]
    whole = (env.root / "a.cbz").read_bytes()
    (env.root / "b.cbz").write_bytes(whole[:100])
    book(env.root / "a.cbz", 9)
    if cancelled:
        # After the unreadable file has been noted, and before the last step.
        monkeypatch.setattr(scanning, "BATCH", 1)
        with monkeypatch.context() as patch:

            def stop(self: scanning._Scan, **kwargs: object) -> None:
                raise JobStopped

            patch.setattr(scanning._Scan, "_check_before_finishing", stop)
            with pytest.raises(JobStopped):
                env.scan()
    env.scan()

    (env.root / "b.cbz").write_bytes(whole)
    env.scan()

    assert ids(env)["b.cbz"] == original
    assert env.progress() == {original: 2}


@pytest.mark.parametrize("fault", ["damaged", "cannot be read"])
def test_a_file_that_stays_unreadable_holds_updates_up_for_one_scan_only(
    env: Env, monkeypatch: pytest.MonkeyPatch, fault: str
) -> None:
    book(env.root / "a.cbz", 1)
    env.scan()
    before = env.comics()["a.cbz"].fingerprint
    (env.root / "bad.cbz").write_bytes(b"junk")
    if fault == "cannot be read":
        fail_on(monkeypatch, "bad.cbz", PermissionError(errno.EACCES, "Permission denied"))
    book(env.root / "a.cbz", 9)

    env.scan()
    assert env.comics()["a.cbz"].fingerprint == before

    env.scan()
    assert env.comics()["a.cbz"].fingerprint != before


def test_a_stalled_copy_does_not_take_the_progress_of_the_comic_it_replaces(env: Env) -> None:
    """02 is renamed to 03, and a new 02 stops part copied for longer than a scan."""
    book(env.root / "02.cbz", 2)
    env.scan()
    env.read("02.cbz", 2)
    original = ids(env)["02.cbz"]
    (env.root / "02.cbz").rename(env.root / "03.cbz")
    arriving = content(env, 7)
    (env.root / "02.cbz").write_bytes(arriving[:100])

    env.scan()
    env.scan()

    assert ids(env)["03.cbz"] == original
    assert statuses(env) == {"02.cbz": FileStatus.UNREADABLE, "03.cbz": FileStatus.PRESENT}

    (env.root / "02.cbz").write_bytes(arriving)
    env.scan()

    assert ids(env)["03.cbz"] == original
    assert ids(env)["02.cbz"] != original
    assert env.progress() == {original: 2}


UNREADABLE = [
    PermissionError(errno.EACCES, "Permission denied"),
    MissingToolError("unar is not installed"),
]


@pytest.mark.parametrize("error", UNREADABLE, ids=["permission", "no tool"])
def test_a_file_that_stays_unreadable_does_not_keep_a_comic_found_elsewhere(
    env: Env, monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    """02 is renamed to 03, and the new 02 cannot be read for several scans."""
    (original,) = numbered(env, 2)
    (env.root / "02.cbz").rename(env.root / "03.cbz")
    book(env.root / "02.cbz", 7)
    with monkeypatch.context() as patch:
        fail_on(patch, "02.cbz", error)
        env.scan()
        env.scan()

        assert ids(env) == {"03.cbz": original}
        assert env.scan().state is JobState.DONE_WITH_ERRORS
        assert ids(env) == {"03.cbz": original}

    env.scan()

    assert ids(env)["03.cbz"] == original
    assert ids(env)["02.cbz"] != original
    assert env.progress() == {original: 2}


def test_a_renamed_chain_is_followed_past_a_file_that_stays_unreadable(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    originals = numbered(env, 1, 2)
    shift(env, 1, 2)
    book(env.root / "01.cbz", 9)
    with monkeypatch.context() as patch:
        fail_on(patch, "01.cbz", PermissionError(errno.EACCES, "Permission denied"))
        env.scan()
        env.scan()
        assert_shifted(env, originals)

    env.scan()

    assert_shifted(env, originals)


def test_a_change_of_permission_does_not_displace_an_unmoved_comic(env: Env) -> None:
    (original,) = numbered(env, 1)
    shutil.copy(env.root / "01.cbz", env.root / "copy.cbz")
    (env.root / "01.cbz").chmod(0)
    try:
        env.scan()
        env.scan()
    finally:
        (env.root / "01.cbz").chmod(0o644)

    assert ids(env)["01.cbz"] == original
    assert ids(env)["copy.cbz"] != original


def test_a_damaged_comic_that_then_cannot_be_read_is_not_displaced(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Its size and time are those of the record, so nothing says it is another file."""
    (original,) = numbered(env, 1)
    whole = (env.root / "01.cbz").read_bytes()
    (env.root / "01.cbz").write_bytes(b"junk")
    env.scan()
    fail_on(monkeypatch, "01.cbz", PermissionError(errno.EACCES, "Permission denied"))
    (env.root / "copy.cbz").write_bytes(whole)

    env.scan()
    env.scan()

    assert ids(env)["01.cbz"] == original
    assert ids(env)["copy.cbz"] != original


# A library whose folder has just moved


def just_moved(env: Env, root: Path) -> None:
    """Marks the library as having just moved to ``root``. Nothing is renamed here."""
    with env.sessions.begin() as session:
        library = session.get_one(Library, env.library_id)
        library.root_path = str(root.relative_to(env.settings.libraries_dir))
        library.just_moved = True
        library.unread_files = {}
    env.root = root


def moved_to(env: Env, name: str = "moved") -> Path:
    """An empty folder under the libraries folder, for a test to put files in."""
    root = env.settings.libraries_dir / name
    root.mkdir()
    return root


def test_after_a_move_another_comic_at_the_same_path_is_a_new_one(env: Env) -> None:
    book(env.root / "c001.cbz", 1)
    env.scan()
    env.read("c001.cbz", 2)
    first = env.comics()["c001.cbz"]

    moved = moved_to(env)
    book(moved / "c001.cbz", 9)
    just_moved(env, moved)

    env.scan()

    # The record at the path keeps its own pages and its progress; the file gets a new comic.
    assert env.comics()["c001.cbz"].id != first.id
    kept = {comic.id: comic for comic in env.comics().values()}[first.id]
    assert kept.fingerprint == first.fingerprint
    assert env.progress() == {first.id: 2}
    assert env.library().pending_missing == 1
    assert env.library().just_moved


def test_after_a_move_a_small_library_is_asked_about(env: Env) -> None:
    for number in range(9):
        book(env.root / f"{number:02}.cbz", number)
    env.scan()

    moved = moved_to(env)
    book(moved / "other.cbz", 99)
    just_moved(env, moved)

    env.scan()

    # Nine is too few to ask about by size alone; a move asks about everything gone.
    assert missing(env) == 0
    assert env.library().pending_missing == 9
    assert env.library().just_moved


def test_after_a_move_confirmed_comics_are_marked(env: Env) -> None:
    for number in range(9):
        book(env.root / f"{number:02}.cbz", number)
    env.scan()
    moved = moved_to(env)
    book(moved / "other.cbz", 99)
    just_moved(env, moved)
    env.scan()
    assert env.library().pending_missing == 9

    job_id = env.service.confirm_missing(env.library_id)
    env.queue.cancel(job_id)

    env.scan()

    assert missing(env) == 9
    assert env.library().pending_missing == 0
    assert env.library().just_moved is False


def test_the_protection_lasts_until_a_file_can_be_read(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    book(env.root / "c001.cbz", 1)
    env.scan()
    env.read("c001.cbz", 2)
    before = env.comics()["c001.cbz"]

    moved = moved_to(env)
    book(moved / "c001.cbz", 9)
    just_moved(env, moved)
    fail_on(monkeypatch, "c001.cbz", PermissionError(errno.EACCES, "Permission denied"))

    env.scan()

    # The file could not be read, so the path keeps its protection and its record.
    assert env.library().just_moved
    assert env.comics()["c001.cbz"].id == before.id

    monkeypatch.setattr(archives, "open_comic", open_comic)
    env.scan()

    kept = {comic.id: comic for comic in env.comics().values()}[before.id]
    assert kept.fingerprint == before.fingerprint
    assert env.progress() == {before.id: 2}


def test_a_file_that_fails_twice_still_holds_the_protection(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    book(env.root / "c001.cbz", 1)
    env.scan()
    env.read("c001.cbz", 2)
    before = env.comics()["c001.cbz"]

    moved = moved_to(env)
    book(moved / "c001.cbz", 9)
    just_moved(env, moved)
    fail_on(monkeypatch, "c001.cbz", PermissionError(errno.EACCES, "Permission denied"))

    env.scan()
    assert env.library().just_moved

    # The same failure again: the file is not newly unreadable, but it has still never
    # been read, and the record at its path describes another file. The mark stays.
    env.scan()

    assert env.library().just_moved
    assert env.comics()["c001.cbz"].id == before.id

    monkeypatch.setattr(archives, "open_comic", open_comic)
    env.scan()

    # Read at last: a different comic at the path, so a new record takes it.
    kept = {comic.id: comic for comic in env.comics().values()}[before.id]
    assert kept.fingerprint == before.fingerprint
    assert env.progress() == {before.id: 2}
    assert env.library().pending_missing == 1


def test_an_offline_scan_keeps_the_protection(env: Env) -> None:
    book(env.root / "c001.cbz", 1)
    env.scan()

    just_moved(env, moved_to(env))

    env.scan()

    assert env.library().status is LibraryStatus.OFFLINE
    assert env.library().just_moved


def test_a_moved_library_that_is_all_there_settles_at_once(env: Env, spy_open: list[str]) -> None:
    for number in range(3):
        book(env.root / f"{number:02}.cbz", number)
    env.scan()
    for number in range(3):
        env.read(f"{number:02}.cbz", 2)
    before = env.state()

    moved = moved_to(env)
    for number in range(3):
        shutil.copy2(env.root / f"{number:02}.cbz", moved / f"{number:02}.cbz")
    just_moved(env, moved)
    spy_open.clear()

    env.scan()

    # Every file is there by size and time, so none is opened and nothing changes.
    assert spy_open == []
    assert env.library().just_moved is False
    assert env.state() == before


def test_after_a_move_a_comic_found_elsewhere_keeps_its_progress(env: Env) -> None:
    book(env.root / "c001.cbz", 1)
    env.scan()
    env.read("c001.cbz", 2)
    first = env.comics()["c001.cbz"]

    moved = moved_to(env)
    (moved / "sub").mkdir()
    book(moved / "c001.cbz", 9)
    shutil.copy2(env.root / "c001.cbz", moved / "sub" / "c001.cbz")
    just_moved(env, moved)

    env.scan()

    assert env.comics()["sub/c001.cbz"].id == first.id
    assert env.comics()["sub/c001.cbz"].fingerprint == first.fingerprint
    assert env.progress() == {first.id: 2}
    assert env.comics()["c001.cbz"].id != first.id


def test_a_deleted_copy_still_waiting_does_not_take_its_twin_s_progress(env: Env) -> None:
    # Two comics of the same pages; one is deleted and waits for its word, and the other's
    # file is then renamed. The scanner cannot tell which comic the file is, so it gives
    # the file a new record and asks about both — the random scans leave this state out,
    # as a person would answer before renaming.
    book(env.root / "a.cbz", 1)
    book(env.root / "b.cbz", 1)
    env.scan()
    env.read("a.cbz", 2)
    twin = env.comics()["a.cbz"]
    copy = env.comics()["b.cbz"]
    (env.root / "b.cbz").unlink()

    moved = moved_to(env)
    shutil.copy2(env.root / "a.cbz", moved / "a.cbz")
    just_moved(env, moved)

    env.scan()
    # The deleted copy waits, and the mark stays while it does.
    assert list(env.library().waiting_ids) == [copy.id]
    assert env.library().just_moved

    (moved / "a.cbz").rename(moved / "c.cbz")

    env.scan()

    comics = env.comics()
    assert comics["c.cbz"].id not in (twin.id, copy.id)
    assert comics["c.cbz"].fingerprint == twin.fingerprint
    # Both old comics are asked about, and no progress moved between ids.
    assert set(env.library().waiting_ids) == {twin.id, copy.id}
    assert env.library().pending_missing == 2
    assert env.progress() == {twin.id: 2}
    assert comics["a.cbz"].id == twin.id
    assert env.library().just_moved


def test_a_never_read_record_with_progress_is_not_given_other_pages(env: Env) -> None:
    # A file that cannot be fully read leaves a record with no pages of its own, but a
    # person can still mark it read. After a move, another comic at that path must not
    # take the record, its progress and its history included.
    book(env.root / "bad.cbz", 1)
    (env.root / "bad.cbz").write_bytes((env.root / "bad.cbz").read_bytes()[:100])
    env.scan()
    env.read("bad.cbz", 2)
    env.finished("bad.cbz")
    before = env.comics()["bad.cbz"]
    assert (before.fingerprint, before.file_status) == (None, FileStatus.UNREADABLE)

    moved = moved_to(env)
    book(moved / "bad.cbz", 9)
    just_moved(env, moved)

    env.scan()

    comics = env.comics()
    assert comics["bad.cbz"].id != before.id
    kept = {comic.id: comic for comic in comics.values()}[before.id]
    assert (kept.fingerprint, kept.file_status) == (None, FileStatus.UNREADABLE)
    assert env.progress() == {before.id: 2}
    assert env.history() == [before.id]
    assert env.library().pending_missing == 1
    assert env.library().just_moved


# Confirmation


def thirty(env: Env) -> None:
    for number in range(30):
        book(env.root / f"{number:02}.cbz", number)
    env.scan()


def remove(env: Env, count: int) -> None:
    for number in range(count):
        (env.root / f"{number:02}.cbz").unlink()


def missing(env: Env) -> int:
    return list(statuses(env).values()).count(FileStatus.MISSING)


def test_many_vanished_comics_wait_to_be_confirmed(env: Env) -> None:
    thirty(env)
    remove(env, 12)

    env.scan()

    assert (missing(env), env.library().pending_missing) == (0, 12)
    assert env.service.libraries()[0].pending_missing == 12

    env.scan()
    assert (missing(env), env.library().pending_missing) == (0, 12)


def test_confirming_marks_them_on_the_next_scan(env: Env) -> None:
    thirty(env)
    remove(env, 12)
    env.scan()

    job_id = env.service.confirm_missing(env.library_id)

    queued = env.queue.get(job_id)
    assert queued is not None
    assert (queued.kind, queued.state) == ("scan", JobState.QUEUED)
    env.queue.cancel(job_id)
    env.scan()
    assert (missing(env), env.library().pending_missing) == (12, 0)
    assert env.library().approved_ids == []


def test_one_more_gone_than_confirmed_is_marked_with_them(env: Env) -> None:
    thirty(env)
    remove(env, 12)
    env.scan()
    env.service.confirm_missing(env.library_id)
    (env.root / "20.cbz").unlink()

    env.scan()

    assert (missing(env), env.library().pending_missing) == (13, 0)
    assert env.library().approved_ids == []


def test_an_approval_is_for_the_comics_that_were_waiting(env: Env, tmp_path: Path) -> None:
    thirty(env)
    before = ids(env)
    for number in range(12):
        (env.root / f"{number:02}.cbz").rename(tmp_path / f"{number:02}.cbz")
    env.scan()
    env.service.confirm_missing(env.library_id)
    for number in range(12):
        (tmp_path / f"{number:02}.cbz").rename(env.root / f"{number:02}.cbz")
    for number in range(12, 24):
        (env.root / f"{number:02}.cbz").unlink()

    env.scan()

    assert (missing(env), env.library().pending_missing) == (0, 12)
    assert env.library().waiting_ids == sorted(before[f"{n:02}.cbz"] for n in range(12, 24))


def test_approved_comics_are_marked_while_many_more_wait(env: Env) -> None:
    thirty(env)
    remove(env, 12)
    env.scan()
    env.service.confirm_missing(env.library_id)
    for number in range(12, 24):
        (env.root / f"{number:02}.cbz").unlink()

    env.scan()

    assert (missing(env), env.library().pending_missing) == (12, 12)


def test_comics_that_come_back_clear_the_question(env: Env, tmp_path: Path) -> None:
    thirty(env)
    shutil.copytree(env.root, tmp_path / "copy")
    remove(env, 12)
    env.scan()

    shutil.copytree(tmp_path / "copy", env.root, dirs_exist_ok=True)
    env.scan()

    assert (missing(env), env.library().pending_missing) == (0, 0)
    with pytest.raises(NothingToConfirm):
        env.service.confirm_missing(env.library_id)


def test_new_comics_do_not_answer_the_question(env: Env) -> None:
    thirty(env)
    remove(env, 12)
    env.scan()
    for number in range(100, 160):
        book(env.root / f"{number}.cbz", number)
    env.scan()
    env.scan()

    assert (missing(env), env.library().pending_missing) == (0, 12)


# Library type


def test_a_change_of_type_reads_the_names_again_without_opening(
    env: Env, spy_open: list[str]
) -> None:
    book(env.root / "Saga v02 c003.cbz", 1)
    env.scan()
    spy_open.clear()
    assert "Number" not in env.fields("Saga v02 c003.cbz")

    env.service.update(env.library_id, type=LibraryType.MANGA)
    env.scan()

    assert spy_open == []
    assert env.fields("Saga v02 c003.cbz")["Number"] == ("3", Source.FILENAME)
    assert env.comics()["Saga v02 c003.cbz"].number_sort == 3

    env.service.update(env.library_id, type=LibraryType.COMICS)
    env.scan()

    assert "Number" not in env.fields("Saga v02 c003.cbz")
    assert env.comics()["Saga v02 c003.cbz"].number_sort == float("inf")


@pytest.mark.parametrize("change", ["rename", "type"])
def test_a_locked_value_from_the_name_is_kept(env: Env, change: str) -> None:
    book(env.root / "Saga 001.cbz", 1)
    env.scan()
    with env.sessions.begin() as session:
        for row in session.scalars(select(ComicField)):
            row.locked = True
    before = env.fields("Saga 001.cbz")

    if change == "rename":
        (env.root / "Saga 001.cbz").rename(env.root / "Other 009.cbz")
    else:
        env.service.update(env.library_id, type=LibraryType.MANGA)
    env.scan()

    (path,) = env.comics()
    assert env.fields(path) == before


def test_a_comic_that_stays_damaged_has_its_name_read_again_for_a_new_type(env: Env) -> None:
    book(env.root / "Saga v02 c003.cbz", 1)
    env.scan()
    (env.root / "Saga v02 c003.cbz").write_bytes(b"junk")
    env.scan()

    env.service.update(env.library_id, type=LibraryType.MANGA)
    env.scan()

    assert env.fields("Saga v02 c003.cbz")["Number"] == ("3", Source.FILENAME)
    assert env.comics()["Saga v02 c003.cbz"].number_sort == 3


def test_a_name_marked_to_be_read_again_is_corrected_and_keeps_progress(
    env: Env, spy_open: list[str]
) -> None:
    path = "Kaiju No. 8 - 12巻/c001.cbz"
    env.service.update(env.library_id, type=LibraryType.MANGA)
    book(env.root / path, 1, comicinfo=info(Publisher="Shueisha"))
    env.scan()
    env.read(path, 2)
    env.finished(path)

    def stored() -> tuple[object, ...]:
        comic = env.comics()[path]
        with env.engine.connect() as connection:
            rows = [
                connection.exec_driver_sql(
                    f"SELECT * FROM {table} WHERE rowid = ?", (comic.id,)
                ).all()
                for table in ("comic_search", "comic_search_trigram")
            ]
        keys = (comic.series_sort, comic.volume_sort, comic.number_sort, comic.title_sort)
        return comic.id, comic.filename_type, keys, rows

    before = stored()
    progress, history = env.progress(), env.history()
    # What the old rule stored for this name, marked to be read again.
    old = {"Series": "Kaiju No.", "Number": "1", "Publisher": "Shueisha"}
    with env.sessions.begin() as session:
        comic = session.get_one(Comic, env.comics()[path].id)
        comic.filename_type = None
        keys = sort_keys(old, path)
        comic.series_sort, comic.volume_sort, comic.number_sort, comic.title_sort = keys
        for row in session.scalars(select(ComicField)):
            if row.name == "Series":
                row.value = old["Series"]
            elif row.name == "Volume":
                session.delete(row)
        SqliteSearchIndex(session).write({comic.id: search_document(old, path)})
    assert stored() != before
    spy_open.clear()

    env.scan()

    assert spy_open == []
    fields = env.fields(path)
    assert fields["Series"] == ("Kaiju No. 8", Source.FILENAME)
    assert fields["Volume"] == ("12", Source.FILENAME)
    assert fields["Publisher"] == ("Shueisha", Source.FILE)
    assert stored() == before
    assert (env.progress(), env.history()) == (progress, history)


@pytest.mark.parametrize("fault", ["cover", "read"])
def test_the_log_says_which_comic_failed(
    env: Env, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, fault: str
) -> None:
    book(env.root / "Saga" / "a.cbz", 1)

    def broken(*args: object) -> None:
        raise RuntimeError("a fault of ours")

    if fault == "cover":
        monkeypatch.setattr(image_drawing, "make_cover", broken)
    else:
        monkeypatch.setattr(archives, "open_comic", broken)

    env.scan()

    assert "Saga/a.cbz" in caplog.text


# Interruption


def busy_library(env: Env) -> None:
    """One of everything: moves, a swap, a change, damage, new files and vanished ones."""
    for number in range(8):
        book(env.root / f"{number}.cbz", number)
    env.scan()
    for number in range(8):
        env.read(f"{number}.cbz", number)
    (env.root / "1.cbz").rename(env.root / "moved.cbz")
    (env.root / "2.cbz").rename(env.root / "t")
    (env.root / "3.cbz").rename(env.root / "2.cbz")
    (env.root / "t").rename(env.root / "3.cbz")
    book(env.root / "4.cbz", 40)
    (env.root / "5.cbz").write_bytes(b"junk")
    (env.root / "6.cbz").unlink()
    book(env.root / "new.cbz", 50)


def test_a_scan_cancelled_at_any_write_ends_up_the_same(
    engine: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    upgrade(engine)
    monkeypatch.setattr(scanning, "BATCH", 1)
    # One at a time, so that new comics get the same ids however often it is run.
    monkeypatch.setattr(scan_reading, "READERS", 1)
    env = Env(engine, tmp_path)
    real = JobContext.raise_if_cancelled
    real_in = JobContext.raise_if_cancelled_in
    stop_at = 0
    calls = 0

    def count() -> None:
        nonlocal calls
        calls += 1
        if calls == stop_at:
            raise JobStopped

    def check(context: JobContext) -> None:
        count()
        real(context)

    def check_in(context: JobContext, repos: Any) -> None:
        count()
        real_in(context, repos)

    monkeypatch.setattr(JobContext, "raise_if_cancelled", check)
    monkeypatch.setattr(JobContext, "raise_if_cancelled_in", check_in)

    def outcome(stop: int) -> object:
        nonlocal stop_at, calls
        with env.sessions.begin() as session:
            for comic in session.scalars(select(Comic)):
                session.delete(comic)
        shutil.rmtree(env.root)
        env.root.mkdir()
        stop_at = 0
        busy_library(env)
        stop_at, calls = stop, 0
        if stop:
            with pytest.raises(JobStopped):
                env.scan()
            assert FileStatus.MISSING not in statuses(env).values()
            stop_at = 0
        env.scan()
        return comparable(env)

    expected = outcome(0)
    total = calls
    assert total >= 10
    for stop in range(1, total + 1):
        assert outcome(stop) == expected, f"stopped at check {stop} of {total}"


def comparable(env: Env) -> object:
    """``state`` without ids, which differ between two runs."""
    progress = env.progress()
    return sorted(
        repr(
            (
                re.sub(r"^/[0-9]+/", "/", path),
                comic.file_status,
                comic.fingerprint,
                progress.get(comic.id),
                sorted(env.fields(path).items()),
            )
        )
        for path, comic in env.comics().items()
    )


@pytest.mark.parametrize("fail", [1, 2, 3])
def test_a_crash_in_the_last_step_changes_nothing_there(
    env: Env, monkeypatch: pytest.MonkeyPatch, fail: int
) -> None:
    """The moves and the missing marks go in one transaction."""
    book(env.root / "a.cbz", 1)
    book(env.root / "b.cbz", 2)
    book(env.root / "c.cbz", 3)
    env.scan()
    (env.root / "a.cbz").rename(env.root / "t")
    (env.root / "b.cbz").rename(env.root / "a.cbz")
    (env.root / "t").rename(env.root / "b.cbz")
    (env.root / "c.cbz").unlink()
    before = env.state()
    calls = 0
    real = scanning.merge_scan

    def crash(*args: Any) -> Any:
        nonlocal calls
        calls += 1
        if calls == fail:
            raise RuntimeError("boom")
        return real(*args)

    if fail < 3:
        monkeypatch.setattr(scanning, "merge_scan", crash)
    else:

        def late(*args: Any, **kwargs: Any) -> bool:
            raise RuntimeError("boom")

        monkeypatch.setattr(scanning, "may_be_marked", late)

    with pytest.raises(RuntimeError):
        env.scan()

    assert env.state() == before


def test_a_never_read_record_removed_during_the_scan_does_not_fail_it(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    (env.root / "b.cbz").write_bytes(b"not a comic")
    make_cbz(env.root / "a.cbz")
    env.scan()
    (env.root / "b.cbz").unlink()
    env.scan()
    moved, never_read = env.comics()["a.cbz"], env.comics()["b.cbz"]
    (env.root / "a.cbz").rename(env.root / "b.cbz")
    real = scanning._Scan._check_before_finishing

    def remove_by_hand(scan: Any, **kwargs: Any) -> None:
        real(scan, **kwargs)
        catalog.CatalogService(SqliteUnitOfWork(env.sessions)).remove_missing(never_read.id)

    monkeypatch.setattr(scanning._Scan, "_check_before_finishing", remove_by_hand)

    assert env.scan().state is JobState.DONE
    assert {path: comic.id for path, comic in env.comics().items()} == {"b.cbz": moved.id}


def credit(name: str) -> str:
    return f"<ComicInfo><Writer>{name}</Writer></ComicInfo>"


@pytest.mark.parametrize("returns_as", ["b.cbz", "z.cbz"], ids=["its old path", "a new path"])
def test_a_comic_removed_during_the_scan_that_finds_its_file_is_new_again(
    env: Env, monkeypatch: pytest.MonkeyPatch, returns_as: str
) -> None:
    monkeypatch.setattr(scan_reading, "READERS", 1)
    book(env.root / "a.cbz", 1, comicinfo=credit("A"))
    env.scan()
    book(env.root / "b.cbz", 2, comicinfo=credit("B"))
    env.scan()
    old = env.comics()["b.cbz"]
    (env.root / "b.cbz").rename(env.settings.config_dir / "away")
    env.scan()
    assert env.comics()["b.cbz"].file_status is FileStatus.MISSING
    (env.settings.config_dir / "away").rename(env.root / returns_as)
    book(env.root / "a2.cbz", 3, comicinfo=credit("C"))
    real = scanning._Scan._load

    def load_then_remove(scan: Any) -> Any:
        known = real(scan)
        catalog.CatalogService(SqliteUnitOfWork(env.sessions)).remove_missing(old.id)
        return known

    monkeypatch.setattr(scanning._Scan, "_load", load_then_remove)

    assert env.scan().state is JobState.DONE

    comics = env.comics()
    assert sorted(comics) == sorted(["a.cbz", "a2.cbz", returns_as])
    writers = {path: env.fields(path)["Writer"][0] for path in comics}
    assert writers == {"a.cbz": "A", "a2.cbz": "C", returns_as: "B"}
    assert old.id not in {comic.id for comic in comics.values()}


def statements_holding_the_lock(env: Env, scan: Callable[[], object]) -> list[str]:
    """What the longest write transaction of ``scan`` asked of the database."""
    transactions: list[list[str]] = []
    current: list[str] | None = None

    def note(connection: Any, cursor: Any, statement: str, *args: Any) -> None:
        nonlocal current
        if statement == "BEGIN IMMEDIATE":
            current = []
            transactions.append(current)
        elif current is not None:
            current.append(statement)

    def ended(connection: Any) -> None:
        nonlocal current
        current = None

    listeners = [("before_cursor_execute", note), ("commit", ended), ("rollback", ended)]
    for name, listener in listeners:
        event.listen(env.engine, name, listener)
    try:
        scan()
    finally:
        for name, listener in listeners:
            event.remove(env.engine, name, listener)
    return max(transactions, key=len)


@pytest.mark.parametrize("renamed", ["the folder", "every file", "the mark"])
def test_the_lock_is_not_held_longer_for_each_comic_moved(env: Env, renamed: str) -> None:
    def statements(count: int) -> list[str]:
        folder = env.root / f"{count}"
        for number in range(count):
            book(folder / f"Saga {number:03}.cbz", count + number, pages=1)
        env.scan()
        if renamed == "the folder":
            folder.rename(env.root / f"moved {count}")
        elif renamed == "every file":
            for number in range(count):
                (folder / f"Saga {number:03}.cbz").rename(folder / f"Paper Girls {number:03}.cbz")
        else:
            for number in range(count):
                book(
                    folder / f"Saga {number:03}.cbz",
                    2 * count + number,
                    pages=1,
                    comicinfo=info(Title=f"New {count:02}-{number:03}"),
                )
            # The library is marked as just moved, so every changed file displaces its
            # record and gets a comic of its own in the last step.
            just_moved(env, env.root)
        return statements_holding_the_lock(env, env.scan)

    few, many = statements(3), statements(60)

    if renamed == "the mark":
        # Each displaced comic gets one insert of its own, which is the work; what must
        # not grow per comic is the bookkeeping the writes used to drag along.
        assert len(many) <= len(few) + 2 * 60
    else:
        assert len(many) <= len(few) + 2
    indexed = [s for s in many if "comic_search" in s and not s.startswith("SELECT")]
    # A folder's name is not searched, so its comics' index rows stay as they are.
    assert len(indexed) == (0 if renamed == "the folder" else 4)
    with env.sessions() as session:
        query = "SELECT count(*) FROM comic_search WHERE comic_search MATCH :q"
        if renamed == "the mark":
            # The displaced records' own index rows stay as they were, so the new
            # titles are what counts the new comics.
            assert session.scalar(text(query), {"q": "new"}) == 63
        else:
            word = "saga" if renamed == "the folder" else "paper"
            assert session.scalar(text(query), {"q": word}) == 63


def test_what_moved_comics_are_searched_by_is_folded_before_the_lock(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    for number in range(3):
        book(env.root / f"Saga {number:03}.cbz", number, pages=1)
    env.scan()
    for number in range(3):
        (env.root / f"Saga {number:03}.cbz").rename(env.root / f"Paper Girls {number:03}.cbz")
    locked = False
    under_lock: list[str] = []
    real = catalog.search_document

    def note(connection: Any, cursor: Any, statement: str, *args: Any) -> None:
        nonlocal locked
        locked = locked or statement == "BEGIN IMMEDIATE"

    def ended(connection: Any) -> None:
        nonlocal locked
        locked = False

    def folding(fields: Any, path: str) -> Any:
        if locked:
            under_lock.append(path)
        return real(fields, path)

    event.listen(env.engine, "before_cursor_execute", note)
    event.listen(env.engine, "commit", ended)
    monkeypatch.setattr(catalog, "search_document", folding)

    env.scan()

    event.remove(env.engine, "before_cursor_execute", note)
    event.remove(env.engine, "commit", ended)
    assert sorted(env.comics()) == [f"Paper Girls {number:03}.cbz" for number in range(3)]
    assert under_lock == []


def test_what_displaced_comics_are_searched_by_is_folded_before_the_lock(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    for number in range(3):
        book(
            env.root / f"Saga {number:03}.cbz",
            number,
            pages=1,
            comicinfo=info(Title=f"Old {number}"),
        )
    env.scan()
    # The new files have no titles, so a guess made from the old records' fields folds
    # the wrong text and has to be folded again under the lock.
    for number in range(3):
        book(env.root / f"Saga {number:03}.cbz", 100 + number, pages=1)
    just_moved(env, env.root)
    locked = False
    under_lock: list[str] = []
    real = catalog.search_document

    def note(connection: Any, cursor: Any, statement: str, *args: Any) -> None:
        nonlocal locked
        locked = locked or statement == "BEGIN IMMEDIATE"

    def ended(connection: Any) -> None:
        nonlocal locked
        locked = False

    def folding(fields: Any, path: str) -> Any:
        if locked:
            under_lock.append(path)
        return real(fields, path)

    event.listen(env.engine, "before_cursor_execute", note)
    event.listen(env.engine, "commit", ended)
    monkeypatch.setattr(catalog, "search_document", folding)

    env.scan()

    event.remove(env.engine, "before_cursor_execute", note)
    event.remove(env.engine, "commit", ended)
    paths = [path for path in env.comics() if not path.startswith("/")]
    assert sorted(paths) == [f"Saga {number:03}.cbz" for number in range(3)]
    assert under_lock == []


def test_a_removed_library_is_not_written_to(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    book(env.root / "a.cbz", 1)
    real = image_drawing.save_cover

    def removed(*args: Any) -> Path:
        env.service.delete(env.library_id)
        # SQLite gives the next library the same id.
        with env.sessions.begin() as session:
            session.add(Library(name="Next", type=LibraryType.COMICS, root_path="next"))
        return real(*args)

    monkeypatch.setattr(image_drawing, "save_cover", removed)

    with pytest.raises(JobStopped):
        env.scan()

    assert env.comics() == {}


def test_a_library_that_no_longer_exists_is_left(env: Env) -> None:
    env.service.delete(env.library_id)
    tidy = env.queue.claim(Lane.SCAN, "test")
    assert tidy is not None and tidy.kind == "tidy_covers"

    assert env.scan().state is JobState.DONE


def test_covers_are_not_made_twice(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    book(env.root / "a.cbz", 1)
    env.scan()
    made: list[object] = []
    monkeypatch.setattr(
        image_drawing, "make_cover", lambda reader, stopped: made.append(reader) or b""
    )

    shutil.copy(env.root / "a.cbz", env.root / "b.cbz")
    env.scan()

    assert made == []
    assert image_rules.COVER_SIZE == (300, 450)


@pytest.mark.parametrize(
    "error, warned", [(AbortedError("decoding was stopped"), False), (ValueError("boom"), True)]
)
def test_only_a_cover_that_failed_is_warned_of_not_one_that_was_stopped(
    env: Env,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
    error: Exception,
    warned: bool,
) -> None:
    def fail(reader: object, stopped: object) -> bytes:
        raise error

    book(env.root / "a.cbz", 1)
    monkeypatch.setattr(image_drawing, "make_cover", fail)

    env.scan()

    assert ("a cover could not be made for a.cbz" in caplog.text) is warned


def test_the_worker_scans_every_library_by_itself(env: Env) -> None:
    """Offline ones too, so that they recover without being asked."""
    book(env.root / "a.cbz", 1)
    with env.sessions.begin() as session:
        session.get_one(Library, env.library_id).status = LibraryStatus.OFFLINE

    scanning.queue_all_scans(SqliteUnitOfWork(env.sessions), env.queue)
    scanning.queue_all_scans(SqliteUnitOfWork(env.sessions), env.queue)

    job = env.queue.claim(Lane.SCAN, "test")
    assert job is not None
    assert (job.kind, job.payload) == ("scan", {"library_id": env.library_id})
    assert env.queue.claim(Lane.SCAN, "test") is None


def test_the_worker_process_scans_at_start(env: Env, tmp_path: Path) -> None:
    book(env.root / "a.cbz", 1)
    child = subprocess.Popen(
        [sys.executable, "-c", "from tankobox.worker.main import run; run()"],
        env=os.environ
        | {
            "TANKOBOX_CONFIG_DIR": str(tmp_path),
            "TANKOBOX_LIBRARIES_DIR": str(env.settings.libraries_dir),
        },
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    try:
        deadline = time.monotonic() + 30
        while not env.comics() and time.monotonic() < deadline:
            time.sleep(0.05)
    finally:
        child.terminate()
        output, _ = child.communicate(timeout=30)

    assert statuses(env) == {"a.cbz": FileStatus.PRESENT}, output.decode()
    assert child.returncode == 0


def test_the_worker_process_clears_half_written_covers_at_start(env: Env, tmp_path: Path) -> None:
    book(env.root / "a.cbz", 1)
    left = tmp_path / "thumbnails" / "ab" / "tmpabcdefgh.tmp"
    left.parent.mkdir(parents=True)
    left.write_bytes(b"half")
    child = subprocess.Popen(
        [sys.executable, "-c", "from tankobox.worker.main import run; run()"],
        env=os.environ
        | {
            "TANKOBOX_CONFIG_DIR": str(tmp_path),
            "TANKOBOX_LIBRARIES_DIR": str(env.settings.libraries_dir),
        },
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    try:
        deadline = time.monotonic() + 30
        while not env.comics() and time.monotonic() < deadline:
            time.sleep(0.05)
    finally:
        child.terminate()
        output, _ = child.communicate(timeout=30)

    assert statuses(env) == {"a.cbz": FileStatus.PRESENT}, output.decode()
    assert not left.exists(), output.decode()


def test_a_scan_keeps_no_search_text_once_it_is_written(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    made: list[scanning.Documents] = []

    class Watched(scanning.Documents):
        def __init__(self) -> None:
            super().__init__()
            made.append(self)

    monkeypatch.setattr(scanning, "Documents", Watched)
    monkeypatch.setattr(scanning, "BATCH", 2)
    for number in range(5):
        make_cbz(env.root / f"Series {number} 001.cbz", files=comic_files(number + 1))

    env.scan()

    assert len(env.comics()) == 5
    assert max(len(documents._made) for documents in made) <= 2


def test_a_scan_writes_the_title_keys_that_the_upgrade_does(env: Env) -> None:
    book(env.root / "z1.cbz", 1, comicinfo=info(Title="Titled", Series="Saga", Number="1"))
    book(env.root / "z2.cbz", 2, comicinfo=info(Series="Saga", Volume="1", Number="2"))
    book(env.root / "z3.cbz", 3)
    book(env.root / "z4.cbz", 4, comicinfo=info(Series="Saga", Volume="Book 1", Number="Annual 2"))
    env.scan()

    def keys() -> dict[str, str]:
        return {path: comic.title_sort for path, comic in env.comics().items()}

    scanned = keys()
    assert scanned["z2.cbz"].startswith("saga\x01")
    # As a database of revision 0010 had them: by title, or else file name. Only the keys
    # differ, so the revision is all there is to put back. The mark of revision 0014 goes
    # with it, as that migration adds the column, and the check of revision 0015, as that
    # one adds the table.
    with env.engine.begin() as connection:
        connection.exec_driver_sql("UPDATE comic SET title_sort = 'old'")
        connection.exec_driver_sql("ALTER TABLE library DROP COLUMN just_moved")
        connection.exec_driver_sql("DROP TABLE library_check")
        connection.exec_driver_sql("UPDATE alembic_version SET version_num = '0010'")
    upgrade(env.engine)

    assert keys() == scanned


@pytest.mark.skipif(os.geteuid() == 0, reason="root may read it all the same")
def test_a_scan_draws_again_a_cover_it_may_not_read(env: Env) -> None:
    book(env.root / "a.cbz", 1)
    env.scan()
    fingerprint = env.comics()["a.cbz"].fingerprint
    assert fingerprint is not None
    cover = image_drawing.cover_path(env.settings.config_dir, fingerprint)
    cover.chmod(0o000)
    # Another time, so that the file is read again.
    os.utime(env.root / "a.cbz", (1, 1))

    env.scan()

    assert cover.read_bytes()
