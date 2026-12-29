"""Random libraries, changed at random and scanned with things going wrong.

A comic's record must follow its file through renames, chains and swaps while other files are
new, copied, replaced, damaged, still arriving or briefly unreadable, while the library's
folder moves, and while scans are stopped. Once a scan has run cleanly, every record is on its
own file and every progress on its own pages.

Some things are left out, as the rules cannot tell them apart or allow only one scan for
them: a fault lasts one scan, unless it is on a new file and the comic that was there can
be read where it went; of comics with the same pages only one is moved, copied or deleted
between scans; and a deleted copy's name is not used again. Each round also confirms what
waits before changing anything, as a person would answer before renaming; a file renamed
while its deleted twin's question is still open is left out, and the scanner's answer
there is the safe one: the file gets a new record, the old keeps its pages and is asked
about. That answer is pinned by
`test_a_deleted_copy_still_waiting_does_not_take_its_twin_s_progress` in `test_scanning.py`.

``TANKOBOX_FUZZ_TRIALS`` raises the number of trials.
"""

import contextlib
import errno
import os
import random
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import Engine, delete
from test_scanning import Env, book, just_moved

from tankobox.application import scanning
from tankobox.application.jobs import JobContext, JobStopped
from tankobox.application.ports.comics import MissingToolError
from tankobox.domain.comic import FileStatus
from tankobox.infrastructure import archives
from tankobox.infrastructure.archives import open_comic
from tankobox.infrastructure.db import upgrade
from tankobox.infrastructure.tables import Comic, Library

NAMES = [f"{number}.cbz" for number in range(9)]
ROUNDS = 4
TRIALS = "TANKOBOX_FUZZ_TRIALS"


def seeds(half: int) -> list[int]:
    """The trials for one of the two tests: the usual 15, and its share of any more asked for."""
    more = max(int(os.environ.get(TRIALS, 0)) - 30, 0)
    return [*range(45 * half, 45 * half + 15), *range(100 + half, 100 + more, 2)]


@dataclass(frozen=True)
class File:
    seed: int
    # The record that should still be its own, if it has one yet.
    comic: int | None = None


class Faults:
    """Files that cannot be read, and a scan stopped at one of its checks."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.unreadable: set[str] = set()
        self.error: Exception = PermissionError(errno.EACCES, "Permission denied")
        self.stop_at = 0
        self.checks = 0
        check = JobContext.raise_if_cancelled
        check_in = JobContext.raise_if_cancelled_in

        def opened(source: Any, limits: Any = None) -> Any:
            if source.name in self.unreadable:
                raise self.error
            return open_comic(source, limits)

        def count() -> None:
            self.checks += 1
            if self.checks == self.stop_at:
                raise JobStopped

        def stopping(context: JobContext) -> None:
            count()
            check(context)

        def stopping_in(context: JobContext, repos: Any) -> None:
            count()
            check_in(context, repos)

        monkeypatch.setattr(archives, "open_comic", opened)
        monkeypatch.setattr(JobContext, "raise_if_cancelled", stopping)
        monkeypatch.setattr(JobContext, "raise_if_cancelled_in", stopping_in)

    def clear(self) -> None:
        self.unreadable, self.stop_at, self.checks = set(), 0, 0
        self.error = PermissionError(errno.EACCES, "Permission denied")


class World:
    def __init__(self, env: Env, originals: list[bytes], prints: list[str], trial: int) -> None:
        self.env = env
        self.originals = originals
        self.prints = prints
        self.rng = random.Random(trial)
        self.files: dict[str, File] = {}
        self.retired: set[str] = set()
        self.seeds = 0
        self.junk = 0
        self.moves = 0
        # Comics confirmed as gone, by id, whenever what waits was approved.
        self.confirmed: set[int] = set()
        # Files given other pages this round: (name, the seed that was, its comic).
        self.replaced: list[tuple[str, int, int | None]] = []
        # The pages each comic's progress was made on.
        self.read: dict[int, int] = {}
        # Changed in this round, and so left alone for the rest of it.
        self.touched: set[int] = set()

    def move_folder(self) -> None:
        """Renames the library's folder, as moving a drive would. The files stay as they are."""
        old = self.env.root
        new = old.with_name(f"{old.name}.moved{self.moves}")
        self.moves += 1
        old.rename(new)
        just_moved(self.env, new)

    def free(self) -> list[str]:
        return [name for name in NAMES if name not in self.files and name not in self.retired]

    def put(self, name: str, seed: int) -> None:
        (self.env.root / name).write_bytes(self.originals[seed])
        self.files[name] = File(seed)
        self.touched.add(seed)

    def new(self) -> str | None:
        if not (free := self.free()) or self.seeds == len(self.originals):
            return None
        name = self.rng.choice(free)
        self.put(name, self.seeds)
        self.seeds += 1
        return name

    def copy(self) -> str | None:
        seeds = sorted({file.seed for file in self.files.values()} - self.touched)
        if not (free := self.free()) or not seeds:
            return None
        name = self.rng.choice(free)
        self.put(name, self.rng.choice(seeds))
        return name

    def delete_copy(self) -> None:
        seeds = [file.seed for file in self.files.values()]
        names = sorted(
            name
            for name, file in self.files.items()
            if seeds.count(file.seed) > 1 and file.seed not in self.touched
        )
        if names:
            name = self.rng.choice(names)
            self.touched.add(self.files.pop(name).seed)
            self.retired.add(name)
            (self.env.root / name).unlink()

    def replace(self) -> list[str]:
        """Writes other pages over a file, as a wrong copy would leave.

        The comic that was there keeps its record while the library is marked as just
        moved, and the file gets a comic of its own. The new pages are ones no file on
        disk holds and no record was made from, so nothing else is confounded with
        them; the seed is spent, as `new` and `insert` spend theirs.
        """
        candidates = sorted(
            name for name, file in self.files.items() if file.seed not in self.touched
        )
        on_disk = {file.seed for file in self.files.values()}
        spare = [seed for seed in range(self.seeds, len(self.originals)) if seed not in on_disk]
        if not candidates or not spare:
            return []
        name = self.rng.choice(candidates)
        old_seed = self.files[name].seed
        old_comic = self.files[name].comic
        new_seed = self.rng.choice(spare)
        self.seeds = new_seed + 1
        (self.env.root / name).write_bytes(self.originals[new_seed])
        self.files[name] = File(new_seed)
        self.touched.add(old_seed)
        self.touched.add(new_seed)
        self.replaced.append((name, old_seed, old_comic))
        return [name]

    def rotate(self) -> list[str]:
        """Renames a few files round, some onto names that are free: chains and swaps."""
        names = [name for name in NAMES if name not in self.retired]
        picked = self.rng.sample(names, self.rng.randint(2, min(4, len(names))))
        seeds = [self.files[name].seed for name in picked if name in self.files]
        if len(set(seeds)) != len(seeds) or self.touched & set(seeds):
            return []
        root = self.env.root
        moving = {name: self.files.pop(name) for name in picked if name in self.files}
        for name in moving:
            (root / name).rename(root / f"{name}.moving")
        arrived = []
        for name, target in zip(picked, picked[1:] + picked[:1], strict=True):
            if name in moving:
                (root / f"{name}.moving").rename(root / target)
                self.files[target] = moving[name]
                arrived.append(target)
        self.touched |= set(seeds)
        return arrived

    def insert(self) -> list[str]:
        """Moves a file to a free name and puts a new one where it was."""
        names = sorted(n for n, file in self.files.items() if file.seed not in self.touched)
        if not names or not self.free() or self.seeds == len(self.originals):
            return []
        name, target = self.rng.choice(names), self.rng.choice(self.free())
        (self.env.root / name).rename(self.env.root / target)
        self.files[target] = self.files.pop(name)
        self.touched.add(self.files[target].seed)
        self.put(name, self.seeds)
        self.seeds += 1
        return [target, name]

    def may_stay_faulty(self, name: str, before: dict[str, File], readable: list[str]) -> bool:
        """Whether a fault on ``name`` may outlast a scan.

        Its pages must be new, so that no record waits for them, and the comic that was at
        the name, if any, must be among the files that moved and can be read.
        """
        seed = self.files[name].seed
        if seed in self.read.values() or any(file.seed == seed for file in before.values()):
            return False
        was = before.get(name)
        return was is None or any(self.files[other].seed == was.seed for other in readable)

    def damage(self) -> None:
        self.junk += 1
        (self.env.root / f"junk{self.junk}.cbz").write_bytes(b"junk")

    def change(self) -> list[str]:
        self.touched = set()
        arrived: list[str] = []
        for _ in range(self.rng.randint(1, 4)):
            kinds = (
                ["rotate"] * 4
                + ["insert"] * 2
                + ["replace"] * 2
                + ["new", "new", "copy", "delete", "damage"]
            )
            kind = self.rng.choice(kinds)
            if kind == "rotate":
                arrived += self.rotate()
            elif kind == "insert":
                arrived += self.insert()
            elif kind == "replace":
                arrived += self.replace()
            elif kind == "new":
                arrived += filter(None, [self.new()])
            elif kind == "copy":
                arrived += filter(None, [self.copy()])
            elif kind == "delete":
                self.delete_copy()
            else:
                self.damage()
        return [name for name in arrived if name in self.files]

    def settle(self) -> None:
        # A deleted copy's comic would wait for its word for good, so what waits is
        # confirmed before the scan that settles the library.
        with self.env.sessions.begin() as session:
            library = session.get_one(Library, self.env.library_id)
            library.approved_ids = list(library.waiting_ids)
            self.confirmed |= set(library.waiting_ids)
        job = self.env.scan()
        # A file that could not be read puts off anything it might be part of, and the
        # scan after decides about those. Settle keeps scanning while anything is put
        # off, a few times at most, so a stuck put-off fails loudly instead of hanging.
        for _ in range(3):
            if not any(reason == scanning._LATER for _, reason in self.env.queue.failures(job.id)):
                break
            job = self.env.scan()
        else:
            raise AssertionError("a comic was put off by four scans in a row")
        comics = self.env.comics()
        for name, file in sorted(self.files.items()):
            comic = comics[name]
            assert comic.file_status is FileStatus.PRESENT, name
            assert comic.fingerprint == self.prints[file.seed], name
            assert file.comic in (None, comic.id), name
            self.files[name] = File(file.seed, comic.id)
            if comic.id not in self.env.progress():
                self.env.read(name, 1)
                self.read[comic.id] = file.seed
        by_id = {comic.id: comic for comic in comics.values()}
        for comic_id, seed in self.read.items():
            assert by_id[comic_id].fingerprint == self.prints[seed], comic_id
        if self.replaced and self.env.library().just_moved:
            # While the mark is up, the comic a replaced file used to hold keeps its
            # pages, and is not marked missing without having been confirmed.
            for name, old_seed, old_comic in self.replaced:
                if old_comic is None:
                    continue
                comic = by_id.get(old_comic)
                assert comic is not None, name
                assert comic.fingerprint == self.prints[old_seed], name
                if comic.file_status is FileStatus.MISSING:
                    assert old_comic in self.confirmed, name

    def round(self, faults: Faults) -> None:
        self.replaced = []
        # A deleted copy still waiting would stand between its pages and the comic that
        # has them, and the scanner, refusing to guess, would give that file a new
        # record. So what waits is confirmed and marked first, as a person would
        # answer the question before renaming files.
        waiting = False
        with self.env.sessions.begin() as session:
            library = session.get_one(Library, self.env.library_id)
            waiting = bool(library.waiting_ids)
            if waiting:
                library.approved_ids = list(library.waiting_ids)
                self.confirmed |= set(library.waiting_ids)
        if waiting:
            self.env.scan()
        before = dict(self.files)
        arrived = self.change()
        if self.replaced and not self.env.library().just_moved:
            # The rule only fires while the mark is up, so a file given other pages
            # comes with a move of the folder.
            self.move_folder()
        if self.rng.random() < 0.2:
            self.move_folder()
        root = self.env.root
        arriving = [name for name in arrived if self.rng.random() < 0.3]
        whole = {name: (root / name).read_bytes() for name in arriving}
        for name, data in whole.items():
            (root / name).write_bytes(data[:60])
        unreadable = set()
        if self.files and self.rng.random() < 0.5:
            # More often than not one that has just arrived, as those are the ones read.
            names = arrived if arrived and self.rng.random() < 0.7 else sorted(self.files)
            unreadable = {self.rng.choice(names)}
        faulty = unreadable | set(arriving)
        readable = [name for name in arrived if name not in faulty]
        lasting = all(self.may_stay_faulty(name, before, readable) for name in faulty)
        scans = self.rng.randint(2, 3) if faulty and lasting else 1
        error = self.rng.choice([faults.error, MissingToolError("unar is not installed")])
        for _ in range(scans):
            faults.unreadable, faults.error = unreadable, error
            if self.rng.random() < 0.4:
                faults.stop_at = self.rng.randint(1, 12)
            with contextlib.suppress(JobStopped):
                self.env.scan()
            faults.clear()
        for name, data in whole.items():
            (root / name).write_bytes(data)
        self.settle()


def reset(env: Env) -> None:
    with env.sessions.begin() as session:
        session.execute(delete(Comic))
        library = session.get_one(Library, env.library_id)
        library.unread_files = {}
        library.just_moved = False
        library.waiting_ids = []
        library.approved_ids = []
        library.pending_missing = 0
        library.root_path = "comics"
    shutil.rmtree(env.root)
    env.root = env.settings.libraries_dir / "comics"
    env.root.mkdir()


def test_the_environment_raises_the_number_of_trials(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(TRIALS, raising=False)
    assert [*seeds(0), *seeds(1)] == [*range(15), *range(45, 60)]

    monkeypatch.setenv(TRIALS, "1001")
    more = [*seeds(0), *seeds(1)]

    assert len(more) == len(set(more)) == 1001
    assert set(range(15)) | set(range(45, 60)) <= set(more)


@pytest.mark.parametrize("half", [0, 1], ids=["first", "second"])
def test_records_follow_their_files(
    engine: Engine, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, half: int
) -> None:
    upgrade(engine)
    env = Env(engine, tmp_path)
    monkeypatch.setattr(scanning, "BATCH", 2)
    originals, prints = [], []
    for seed in range(24):
        path = book(tmp_path / "originals" / f"{seed}.cbz", seed, pages=1)
        originals.append(path.read_bytes())
        with open_comic(path) as comic:
            prints.append(comic.fingerprint())
    faults = Faults(monkeypatch)

    for trial in seeds(half):
        reset(env)
        world = World(env, originals, prints, trial)
        for _ in range(5):
            world.new()
        world.settle()
        for number in range(ROUNDS):
            try:
                world.round(faults)
            except AssertionError as error:
                raise AssertionError(f"trial {trial}, round {number}: {error}") from error
