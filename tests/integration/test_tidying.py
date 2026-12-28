"""What is cleared away after a scan: covers no comic has, and old finished jobs.

A cover is Tankobox's own and can be drawn again, but the sweep must still keep every one that
a comic has, and touch nothing else in its folder.
"""

import errno
import logging
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

import pytest
from sqlalchemy import Engine, func, select
from test_scanning import Env, book

from tankobox.application import tidying
from tankobox.application.jobs import (
    KEPT_PER_KIND,
    NEWEST_STREAMED,
    JobContext,
    JobState,
    JobStopped,
    Lane,
)
from tankobox.domain.comic import FileStatus, LibraryType
from tankobox.infrastructure.db import upgrade
from tankobox.infrastructure.image_drawing import CoverFiles
from tankobox.infrastructure.job_repository import SqliteJobs
from tankobox.infrastructure.tables import Job as JobRow
from tankobox.infrastructure.unit_of_work import SqliteUnitOfWork


@pytest.fixture
def env(engine: Engine, tmp_path: Path) -> Env:
    upgrade(engine)
    return Env(engine, tmp_path)


def covers(env: Env) -> CoverFiles:
    return CoverFiles(env.settings.config_dir)


def cover_of(env: Env, path: str) -> Path:
    fingerprint = env.comics()[path].fingerprint
    assert fingerprint is not None
    return covers(env).path(fingerprint)


def run_queued(env: Env) -> list[str]:
    """Runs what a removal left in the scan lane, as the worker would."""
    ran = []
    while job := env.queue.claim(Lane.SCAN, "test"):
        context = JobContext(env.queue, job, threading.Event())
        assert job.kind == "tidy_covers"
        tidying.tidy_covers(
            context, job.payload, uow=SqliteUnitOfWork(env.sessions), covers=covers(env)
        )
        env.queue.finish(job)
        ran.append(job.kind)
    return ran


def test_a_scan_removes_the_cover_of_a_file_that_was_replaced(env: Env) -> None:
    book(env.root / "a.cbz", 1)
    env.scan()
    old = cover_of(env, "a.cbz")
    note = old.with_suffix(".failed")
    note.write_text("{}")
    book(env.root / "a.cbz", 2)

    env.scan()

    assert not old.exists()
    assert not note.exists()
    assert cover_of(env, "a.cbz").exists()


def test_a_missing_comic_keeps_its_cover(env: Env) -> None:
    book(env.root / "a.cbz", 1)
    book(env.root / "b.cbz", 2)
    env.scan()
    cover = cover_of(env, "a.cbz")
    (env.root / "a.cbz").unlink()

    env.scan()

    assert env.comics()["a.cbz"].file_status is FileStatus.MISSING
    assert cover.exists()


def test_removing_a_library_removes_the_covers_no_other_has(env: Env) -> None:
    book(env.root / "shared.cbz", 1)
    book(env.root / "own.cbz", 2)
    env.scan()
    shared, own = cover_of(env, "shared.cbz"), cover_of(env, "own.cbz")
    other = env.settings.libraries_dir / "other"
    other.mkdir()
    shutil.copy(env.root / "shared.cbz", other / "shared.cbz")
    second = env.service.add("Other", LibraryType.COMICS, "other")
    first_job = env.queue.claim(Lane.SCAN, "test")
    assert first_job is not None
    env.queue.finish(first_job)
    env.library_id, first = second.id, env.library_id
    env.scan()

    env.service.delete(first)

    assert run_queued(env) == ["tidy_covers"]
    assert shared.exists()
    assert not own.exists()

    env.service.delete(second.id)

    assert run_queued(env) == ["tidy_covers"]
    assert not shared.exists()


def test_only_files_that_can_be_covers_are_touched(env: Env, tmp_path: Path) -> None:
    book(env.root / "a.cbz", 1)
    env.scan()
    thumbnails = env.settings.config_dir / "thumbnails"
    digest = "ab" + "0" * 62
    name = f"v1-{digest}.webp"
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    outside = elsewhere / f"v1-cd{'0' * 62}.webp"
    outside.write_bytes(b"not ours")
    others = [
        thumbnails / "notes.txt",
        thumbnails / name,  # A cover's name, but not where covers are.
        thumbnails / "ab" / "notes.webp",
        thumbnails / "ab" / f"{name}.bak",
        thumbnails / "ab" / "part.tmp",
        thumbnails / "ef" / name,  # In another cover's folder.
    ]
    for path in others:
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(b"not ours")
    linked_file = thumbnails / "ab" / f"v1-ab{'1' * 62}.webp"
    linked_file.symlink_to(outside)
    linked_folder = thumbnails / "cd"
    linked_folder.symlink_to(elsewhere, target_is_directory=True)

    env.scan()

    assert all(path.exists() for path in others)
    assert linked_file.is_symlink()
    assert linked_folder.is_symlink()
    assert outside.exists()


def test_a_thumbnails_folder_that_is_a_link_is_left_alone(env: Env, tmp_path: Path) -> None:
    elsewhere = tmp_path / "elsewhere"
    stray = elsewhere / "ab" / f"v1-ab{'0' * 62}.webp"
    stray.parent.mkdir(parents=True)
    stray.write_bytes(b"not ours")
    env.settings.config_dir.mkdir(parents=True, exist_ok=True)
    (env.settings.config_dir / "thumbnails").symlink_to(elsewhere, target_is_directory=True)

    env.scan()

    assert stray.exists()


@pytest.mark.parametrize("swapped", ["thumbnails", "its folder"])
def test_a_folder_swapped_for_a_link_after_listing_loses_no_file(
    env: Env, tmp_path: Path, swapped: str
) -> None:
    store = covers(env)
    fingerprint = f"v1:{'a' * 64}"
    cover = store.save(fingerprint, b"ours")
    cover.with_suffix(".failed").write_bytes(b"note")
    assert store.stored() == [fingerprint]
    folder = cover.parent if swapped == "its folder" else cover.parent.parent
    elsewhere = tmp_path / "elsewhere"
    folder.rename(elsewhere)
    folder.symlink_to(elsewhere, target_is_directory=True)
    kept = sorted(path for path in elsewhere.rglob("*") if path.is_file())

    with pytest.raises(OSError):
        store.remove(fingerprint)

    assert sorted(path for path in elsewhere.rglob("*") if path.is_file()) == kept
    assert len(kept) == 2


def test_removing_a_cover_that_is_not_there_is_no_fault(env: Env) -> None:
    covers(env).remove(f"v1:{'a' * 64}")
    covers(env).save(f"v1:{'b' * 64}", b"one")

    covers(env).remove(f"v1:{'a' * 64}")

    assert covers(env).stored() == [f"v1:{'b' * 64}"]


@pytest.mark.skipif(os.geteuid() == 0, reason="root may read it all the same")
def test_a_folder_of_covers_that_cannot_be_read_is_warned_of_and_the_rest_are_swept(
    env: Env, caplog: pytest.LogCaptureFixture
) -> None:
    store = covers(env)
    closed, open_one = f"v1:{'a' * 64}", f"v1:{'b' * 64}"
    store.save(closed, b"one")
    store.save(open_one, b"two")
    folder = store.path(closed).parent
    folder.chmod(0o000)
    book(env.root / "a.cbz", 1)

    try:
        env.scan()
    finally:
        folder.chmod(0o755)

    assert store.path(closed).exists()
    assert not store.path(open_one).exists()
    [warning] = [record for record in caplog.records if record.levelname != "INFO"]
    assert warning.levelname == "WARNING"
    assert "could not be read" in warning.getMessage()
    assert warning.exc_info is None


def test_a_cover_drawn_while_the_covers_are_listed_survives(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """As the cover job does, in its own lane, for a comic that is there."""
    book(env.root / "a.cbz", 1)
    env.scan()
    cover = cover_of(env, "a.cbz")
    cover.unlink()
    listed = CoverFiles.stored
    fingerprint = env.comics()["a.cbz"].fingerprint
    assert fingerprint is not None

    def drawn_meanwhile(store: CoverFiles) -> list[str]:
        store.save(fingerprint, b"cover")
        return listed(store)

    monkeypatch.setattr(CoverFiles, "stored", drawn_meanwhile)

    tidying.remove_unused_covers(
        SqliteUnitOfWork(env.sessions), covers(env), stopping=lambda: False
    )

    assert cover.read_bytes() == b"cover"


def test_a_cover_that_cannot_be_removed_is_logged_and_the_rest_still_go(
    env: Env, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    store = covers(env)
    stuck, other = f"v1:{'a' * 64}", f"v1:{'b' * 64}"
    store.save(stuck, b"one")
    store.save(other, b"two")
    remove = CoverFiles.remove

    def failing(files: CoverFiles, fingerprint: str) -> None:
        if fingerprint == stuck:
            raise PermissionError(13, "Permission denied")
        remove(files, fingerprint)

    monkeypatch.setattr(CoverFiles, "remove", failing)
    book(env.root / "a.cbz", 1)

    job = env.scan()

    assert job.state is JobState.DONE
    assert store.path(stuck).exists()
    assert not store.path(other).exists()
    assert "could not be removed" in caplog.text


@pytest.mark.parametrize("what", ["covers", "jobs"])
def test_a_tidy_up_that_fails_does_not_fail_the_scan(
    env: Env, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, what: str
) -> None:
    def fail(*args: object) -> None:
        raise OSError(5, "Input/output error")

    if what == "covers":
        monkeypatch.setattr(CoverFiles, "stored", fail)
    else:
        monkeypatch.setattr(SqliteJobs, "drop_finished", fail)
    book(env.root / "a.cbz", 1)

    assert env.scan().state is JobState.DONE
    assert "Input/output error" in caplog.text


def jobs_kept(env: Env) -> int:
    with env.sessions() as session:
        return session.scalars(select(func.count()).select_from(JobRow)).one()


@pytest.mark.parametrize("offline", [False, True], ids=["scanned", "offline"])
def test_a_scan_drops_the_finished_jobs_beyond_the_newest(env: Env, offline: bool) -> None:
    book(env.root / "a.cbz", 1)
    env.scan()
    if offline:
        shutil.rmtree(env.root)
    runs = NEWEST_STREAMED + 5

    for _ in range(runs):
        previous = env.scan()

    # The one that ran the last tidy-up was still running then.
    assert jobs_kept(env) == NEWEST_STREAMED
    assert KEPT_PER_KIND < NEWEST_STREAMED
    [(latest, _)] = env.queue.latest_scans(1)
    assert latest.id == previous.id


def test_tidying_drops_every_old_job_a_few_at_a_time(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    for _ in range(NEWEST_STREAMED + 9):
        env.queue.enqueue("other", {}, Lane.LONG)
        job = env.queue.claim(Lane.LONG, "test")
        assert job is not None
        env.queue.finish(job)
    monkeypatch.setattr("tankobox.application.jobs._DROPPED_AT_ONCE", 4)

    assert env.queue.prune() == 9
    assert jobs_kept(env) == NEWEST_STREAMED


def old_jobs(env: Env, count: int) -> None:
    """Finished jobs beyond those that are kept."""
    for _ in range(NEWEST_STREAMED + count):
        env.queue.enqueue("other", {}, Lane.LONG)
        job = env.queue.claim(Lane.LONG, "test")
        assert job is not None
        env.queue.finish(job)


class Watched(threading.Event):
    """Notes how long each wait for it was to be, and waits for none of them."""

    def __init__(self) -> None:
        super().__init__()
        self.waits: list[float | None] = []

    def wait(self, timeout: float | None = None) -> bool:
        self.waits.append(timeout)
        return self.is_set()


def test_one_tidy_up_removes_only_so_many_and_the_next_goes_on(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    old_jobs(env, 10)
    monkeypatch.setattr("tankobox.application.jobs._DROPPED_AT_ONCE", 3)
    monkeypatch.setattr("tankobox.application.jobs._BATCHES_AT_ONCE", 2)
    stopping = Watched()

    assert env.queue.prune(stopping) == 6
    assert jobs_kept(env) == NEWEST_STREAMED + 4
    # A gap between the batches lets whatever else is waiting to write go first.
    assert [wait for wait in stopping.waits if wait] == [0.1]
    assert env.queue.prune(stopping) == 4
    assert jobs_kept(env) == NEWEST_STREAMED


def test_tidying_stops_when_the_worker_is_stopping(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    old_jobs(env, 10)
    monkeypatch.setattr("tankobox.application.jobs._DROPPED_AT_ONCE", 3)
    stopping = Watched()
    drop = SqliteJobs.drop_finished

    def stop_during_the_first(jobs: SqliteJobs, keep: int, spare: int, limit: int) -> int:
        stopping.set()
        return drop(jobs, keep, spare, limit)

    monkeypatch.setattr(SqliteJobs, "drop_finished", stop_during_the_first)

    assert env.queue.prune(stopping) == 3
    assert env.queue.prune(stopping) == 0


def test_a_job_told_to_stop_tidies_no_jobs(env: Env) -> None:
    old_jobs(env, 5)
    env.queue.enqueue("scan", {}, Lane.SCAN)
    job = env.queue.claim(Lane.SCAN, "test")
    assert job is not None
    stopping = threading.Event()
    stopping.set()

    JobContext(env.queue, job, stopping).prune_jobs()

    assert jobs_kept(env) == NEWEST_STREAMED + 6


def stored_covers(env: Env, count: int) -> CoverFiles:
    store = covers(env)
    for number in range(count):
        store.save(f"v1:{number:064x}", b"cover")
    return store


def stop_at_the_first_removal(monkeypatch: pytest.MonkeyPatch, stopping: threading.Event) -> None:
    remove = CoverFiles.remove

    def stop(files: CoverFiles, fingerprint: str) -> None:
        stopping.set()
        remove(files, fingerprint)

    monkeypatch.setattr(CoverFiles, "remove", stop)


def test_removing_unused_covers_stops_when_the_worker_is_stopping(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = stored_covers(env, 5)
    env.queue.enqueue("tidy_covers", {}, Lane.SCAN)
    job = env.queue.claim(Lane.SCAN, "test")
    assert job is not None
    stopping = threading.Event()
    stop_at_the_first_removal(monkeypatch, stopping)

    # Stopped rather than done, so that the job is run again for the rest.
    with pytest.raises(JobStopped):
        tidying.tidy_covers(
            JobContext(env.queue, job, stopping),
            job.payload,
            uow=SqliteUnitOfWork(env.sessions),
            covers=store,
        )

    assert len(store.stored()) == 4


def test_the_tidy_up_after_a_scan_stops_without_failing_the_scan(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = stored_covers(env, 5)
    env.queue.enqueue("scan", {}, Lane.SCAN)
    job = env.queue.claim(Lane.SCAN, "test")
    assert job is not None
    stopping = threading.Event()
    stop_at_the_first_removal(monkeypatch, stopping)

    tidying.tidy_after_scan(
        JobContext(env.queue, job, stopping), SqliteUnitOfWork(env.sessions), store
    )

    assert len(store.stored()) == 4


def test_an_unused_cover_that_may_not_be_read_is_still_removed(env: Env) -> None:
    store = stored_covers(env, 1)
    [fingerprint] = store.stored()
    store.path(fingerprint).chmod(0o000)
    book(env.root / "a.cbz", 1)

    env.scan()

    assert not store.path(fingerprint).exists()


# What a killed process leaves behind, which the worker clears before anything can write.


def half_written(folder: Path, name: str = "tmpabcdefgh.tmp") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    path.write_bytes(b"half")
    return path


KILLED_WHILE_SAVING = """
import os, signal, sys
from pathlib import Path
from tankobox.infrastructure.image_drawing import CoverFiles

Path.replace = lambda self, target: os.kill(os.getpid(), signal.SIGKILL)
CoverFiles(Path(sys.argv[1])).save("v1:" + "ab" * 32, b"cover")
"""


def test_a_cover_left_half_written_by_a_killed_process_is_removed_at_start(
    env: Env, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    child = subprocess.run(
        [sys.executable, "-c", KILLED_WHILE_SAVING, str(env.settings.config_dir)],
        check=False,
        timeout=60,
    )
    assert child.returncode == -signal.SIGKILL
    folder = env.settings.config_dir / "thumbnails" / "ab"
    [left] = folder.iterdir()
    assert left.suffix == ".tmp"

    covers(env).tidy_at_start()

    assert list(folder.iterdir()) == []
    assert ("INFO", "unfinished covers removed: 1") in [
        (record.levelname, record.getMessage()) for record in caplog.records
    ]


def test_the_names_of_temporary_files_are_those_that_are_removed(env: Env) -> None:
    folder = env.settings.config_dir / "thumbnails" / "ab"
    folder.mkdir(parents=True)
    for _ in range(200):
        descriptor, _name = tempfile.mkstemp(dir=folder, suffix=".tmp")
        os.close(descriptor)

    covers(env).tidy_at_start()

    assert list(folder.iterdir()) == []


def test_tidying_at_start_removes_only_half_written_covers(env: Env, tmp_path: Path) -> None:
    store = covers(env)
    cover = store.save(f"v1:{'ab' * 32}", b"cover")
    note = cover.with_suffix(".failed")
    note.write_text("{}")
    thumbnails = env.settings.config_dir / "thumbnails"
    others = [
        cover,
        note,
        half_written(thumbnails / "ab", "part.tmp"),
        half_written(thumbnails / "ab", "tmpabcdefgh.tmp.bak"),
        half_written(thumbnails),
        half_written(thumbnails / "notes"),
    ]
    (thumbnails / "ab" / "tmpabcdefgh.tmp").mkdir()
    others.append(half_written(thumbnails / "ab" / "tmpabcdefgh.tmp"))
    outside = half_written(tmp_path / "elsewhere")
    link = thumbnails / "ab" / "tmpbbbbbbbb.tmp"
    link.symlink_to(outside)

    store.tidy_at_start()

    assert all(path.exists() for path in others)
    assert link.is_symlink()
    assert outside.exists()


@pytest.mark.parametrize("linked", ["thumbnails", "thumbnails/ab"])
def test_tidying_at_start_follows_no_link(env: Env, tmp_path: Path, linked: str) -> None:
    elsewhere = tmp_path / "elsewhere"
    # Where the link to all the covers would find it, and where the link to one folder would.
    outside = half_written(elsewhere / "ab" if linked == "thumbnails" else elsewhere)
    link = env.settings.config_dir / linked
    link.parent.mkdir(parents=True)
    link.symlink_to(elsewhere, target_is_directory=True)

    covers(env).tidy_at_start()

    assert outside.exists()
    assert link.is_symlink()


def test_a_folder_of_covers_swapped_for_a_link_while_tidying_loses_no_file(
    env: Env, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = env.settings.config_dir / "thumbnails" / "ab"
    half_written(folder)
    elsewhere = tmp_path / "elsewhere"
    outside = half_written(elsewhere)
    listed = os.scandir

    def swapped_once_open(path: int | str | Path) -> object:
        # The folder of covers is listed by its descriptor, which is open by now.
        if isinstance(path, int) and os.path.samestat(os.fstat(path), folder.lstat()):
            folder.rename(tmp_path / "moved")
            folder.symlink_to(elsewhere, target_is_directory=True)
        return listed(path)

    monkeypatch.setattr(os, "scandir", swapped_once_open)

    covers(env).tidy_at_start()

    assert outside.exists()
    assert not (tmp_path / "moved" / "tmpabcdefgh.tmp").exists()


def test_tidying_at_start_with_no_covers_yet_is_no_fault(
    env: Env, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO)
    env.settings.config_dir.mkdir(parents=True, exist_ok=True)
    caplog.clear()

    covers(env).tidy_at_start()

    assert caplog.records == []


def test_a_half_written_cover_that_cannot_be_removed_is_logged_and_the_rest_still_go(
    env: Env, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    folder = env.settings.config_dir / "thumbnails" / "ab"
    both = [half_written(folder, "tmpaaaaaaaa.tmp"), half_written(folder, "tmpbbbbbbbb.tmp")]
    unlink = os.unlink
    stuck: list[str] = []

    def failing(path: str, *, dir_fd: int | None = None) -> None:
        if not stuck:
            stuck.append(path)
            raise OSError(errno.EIO, "Input/output error")
        unlink(path, dir_fd=dir_fd)

    monkeypatch.setattr(os, "unlink", failing)

    covers(env).tidy_at_start()

    assert [path.name for path in both if path.exists()] == stuck
    [warning] = [record for record in caplog.records if record.levelname != "INFO"]
    assert warning.levelname == "WARNING"
    assert "Input/output error" in warning.getMessage()


def warnings_in(caplog: pytest.LogCaptureFixture) -> list[logging.LogRecord]:
    return [record for record in caplog.records if record.levelname == "WARNING"]


@pytest.mark.skipif(os.geteuid() == 0, reason="root may write to it all the same")
def test_cover_folders_that_are_not_ours_are_named_once_at_start(
    env: Env, caplog: pytest.LogCaptureFixture
) -> None:
    thumbnails = env.settings.config_dir / "thumbnails"
    closed, read_only = thumbnails / "ab", thumbnails / "cd"
    closed.mkdir(parents=True)
    # One there that can't be removed is part of the same line.
    half_written(read_only)
    ours = half_written(thumbnails / "ef")
    closed.chmod(0o000)
    read_only.chmod(0o500)

    try:
        covers(env).tidy_at_start()
    finally:
        closed.chmod(0o755)
        read_only.chmod(0o755)

    [warning] = warnings_in(caplog)
    assert warning.exc_info is None
    said = warning.getMessage()
    assert "2 folders of covers" in said
    assert str(closed) in said
    # They are ours, so giving them to us again would change nothing.
    assert "sudo chmod -R u+rwX config" in said
    assert "chown" not in said
    assert not ours.exists()


@pytest.mark.skipif(os.geteuid() == 0, reason="root may write to it all the same")
@pytest.mark.parametrize("mode", [0o300, 0o500], ids=["may not be listed", "read only"])
def test_a_thumbnails_folder_that_is_not_ours_is_named(
    env: Env, caplog: pytest.LogCaptureFixture, mode: int
) -> None:
    thumbnails = env.settings.config_dir / "thumbnails"
    thumbnails.mkdir(parents=True)
    thumbnails.chmod(mode)

    try:
        covers(env).tidy_at_start()
    finally:
        thumbnails.chmod(0o755)

    [warning] = warnings_in(caplog)
    assert f"1 folder of covers, such as {thumbnails}," in warning.getMessage()


@pytest.mark.skipif(os.geteuid() == 0, reason="root may write to it all the same")
def test_a_config_folder_where_covers_cannot_be_made_is_named(
    env: Env, caplog: pytest.LogCaptureFixture
) -> None:
    config = env.settings.config_dir
    config.mkdir(parents=True, exist_ok=True)
    config.chmod(0o500)

    try:
        covers(env).tidy_at_start()
    finally:
        config.chmod(0o755)

    [warning] = warnings_in(caplog)
    assert f"1 folder of covers, such as {config}," in warning.getMessage()


def test_cover_folders_that_are_ours_log_nothing(
    env: Env, caplog: pytest.LogCaptureFixture
) -> None:
    covers(env).save(f"v1:{'ab' * 32}", b"cover")

    covers(env).tidy_at_start()

    assert warnings_in(caplog) == []


@pytest.mark.skipif(os.geteuid() == 0, reason="root may list it all the same")
def test_a_cover_folder_that_may_not_be_listed_is_named(
    env: Env, caplog: pytest.LogCaptureFixture
) -> None:
    folder = env.settings.config_dir / "thumbnails" / "ab"
    folder.mkdir(parents=True)
    folder.chmod(0o300)

    try:
        covers(env).tidy_at_start()
    finally:
        folder.chmod(0o755)

    [warning] = warnings_in(caplog)
    assert f"1 folder of covers, such as {folder}," in warning.getMessage()


def test_a_folder_of_covers_that_becomes_a_link_before_it_is_opened_is_left_alone(
    env: Env, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    thumbnails = env.settings.config_dir / "thumbnails"
    half_written(thumbnails / "ab")
    other = half_written(thumbnails / "cd")
    outside = half_written(tmp_path / "elsewhere")
    opened = os.open

    def swapped_first(path: Path | str, flags: int, mode: int = 0o777, *, dir_fd=None) -> int:
        if path == "ab":
            (thumbnails / "ab").rename(tmp_path / "moved")
            (thumbnails / "ab").symlink_to(outside.parent, target_is_directory=True)
        return opened(path, flags, mode, dir_fd=dir_fd)

    monkeypatch.setattr(os, "open", swapped_first)

    covers(env).tidy_at_start()

    assert outside.exists()
    assert not other.exists()
    [warning] = warnings_in(caplog)
    assert str(thumbnails / "ab") in warning.getMessage()


def test_a_thumbnails_folder_that_is_a_link_is_said_to_be_one(
    env: Env, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    elsewhere = tmp_path / "elsewhere"
    outside = half_written(elsewhere / "ab")
    env.settings.config_dir.mkdir(parents=True, exist_ok=True)
    link = env.settings.config_dir / "thumbnails"
    link.symlink_to(elsewhere, target_is_directory=True)

    covers(env).tidy_at_start()

    [warning] = warnings_in(caplog)
    assert warning.getMessage() == (
        f"{link} is a link, so half-written covers there are not removed."
        " Covers are still saved through it."
    )
    assert outside.exists()


@pytest.mark.skipif(os.geteuid() == 0, reason="root may enter it all the same")
def test_a_thumbnails_folder_that_may_not_be_entered_does_not_stop_the_start(
    env: Env, caplog: pytest.LogCaptureFixture
) -> None:
    thumbnails = env.settings.config_dir / "thumbnails"
    (thumbnails / "ab").mkdir(parents=True)
    thumbnails.chmod(0o400)

    try:
        covers(env).tidy_at_start()
    finally:
        thumbnails.chmod(0o755)

    [warning] = warnings_in(caplog)
    assert "sudo chmod -R u+rwX config" in warning.getMessage()
