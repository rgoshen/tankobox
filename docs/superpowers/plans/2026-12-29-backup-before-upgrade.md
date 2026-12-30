# Backup Before an Upgrade Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Tankobox keeps a checked copy of its database before a new version changes it, and does not upgrade if it can't.

**Architecture:** `tankobox serve` asks `infrastructure/db.py` how the database compares with this version. If it is behind, `application/backups.py` picks the name, has the copy made through a port, and clears old ones. `infrastructure/backup_files.py` does the disk and SQLite work. Only then does `upgrade()` run.

**Tech Stack:** Python 3.14, `sqlite3` and `fcntl` of the standard library, SQLAlchemy, Alembic 1.20, pytest, bash and Docker for the container test. No new dependency.

**Spec:** `docs/superpowers/specs/2026-12-29-database-backups-design.md`, "Building it", pull request 1. It is in this branch.

**Issue:** 106, which stays open: this is the first of four parts, which are built one after another in one worktree. **Branch:** `feature/backup-before-upgrade`, from the branch that holds this plan, to `develop`. It is merged before issues 96 and 98, which are built at the same time in worktrees of their own.

**Pull request title:** `feat: keep a backup of the database before an upgrade, so that you can go back`

## Global Constraints

- No page, no route, no migration, no new setting, no new dependency.
- A backup is made only when the database is about to change: never for a new database, nor for one that is up to date.
- `/config/backups` is made with permission 0700. A folder that is there already keeps its own. Every file in it is made with 0600. A link is refused.
- Name: `2026-12-29T031500Z_upgrade_0.3.0_0015.db`: UTC time, kind, the Tankobox version that used the database, the database version. A name that is taken gets `-2`, then `-3`, before `.db`.
- Kept: the newest from each of the last 3 database versions. Clearing happens only after a new backup has succeeded. Files with other names are never listed or removed.
- Room needed: the database, its `-wal`, and 100 MB (100,000,000 bytes) more.
- Time limit: 10 minutes for copying and checking together.
- If the backup fails, there is no upgrade, nothing is started, and the exit code is 1.
- The copy is checked and flushed (file, rename, folder) before the upgrade starts.
- Log lines are for the person who runs Tankobox: one line for each problem, with no traceback for a foreseen one, and never a title or a path from a library.
- `application/` imports no `sqlite3` and nothing from `infrastructure` (`tests/unit/test_layers.py`).
- `CLAUDE.md` and `AGENTS.md` change together. Every commit has its `SUMMARY.md` entry first, and no co-author or AI lines.

## Review Focus

Not named by the design, and likely to bite. Each has a test in the task given.

1. **The clock is wrong, say 1970 after a power cut on a NAS.** The backup just made must not be the one cleared as "oldest" (Task 1).
2. **`docker stop` during a long copy.** Tankobox stops at once and says it was told to, not that the backup failed (Tasks 2 and 3).
3. **The disk is full, but no upgrade is due.** Tankobox starts as it does today; noting its version must not stop it (Task 3).
4. **Someone keeps other files in `backups`,** such as `before-holiday.db`. They stay (Task 1).
5. **The noted version is not a version,** say `../../x`, in a database from elsewhere. It must not reach a file name (Task 1).

## Decisions made here

- **What counts as "the last 3 database versions":** the version of the backup just made, and the two others whose newest backups are the most recent. The one just made is kept whatever its date says.
- **The quick check, not the full one.** `VACUUM INTO` builds the indexes anew, so what the full check adds is of little use here. On 373 MB it took 2.7 s against 0.2 s.
- **Leftover `.part` files are removed at each start,** not only when an upgrade is due. Nothing is removed while another process holds the lock.
- **The time limit can't end a read that the disk never answers.** SQLite looks at the clock between steps. The log says "Backing up the database" first, so that such a wait can be seen.
- **The first release with this makes no backup when it follows 0.2.0,** as both have database version 0015. It notes its version, and the next upgrade that changes the database is the first with a backup. From 0.1.1 or older, there is one at once.
- **One kind for now,** `upgrade`. The others come with the parts that make them.

**Tried for this plan,** with the image's SQLite 3.46.1, read-only and as an ordinary user: `VACUUM INTO` an empty file made first with 0600 keeps that permission; it needs no room in `/tmp` (1 MB was enough for 373 MB); it takes in what is only in the `-wal`; a full disk leaves both `.part` and `.part-journal`; the progress handler stops it. On a Docker Desktop shared folder, locking and flushing worked, and 48 MB took 0.6 s.

## Files

| File | For |
|---|---|
| `src/tankobox/application/ports/backups.py` (new) | What the use case needs from the disk, and what can go wrong |
| `src/tankobox/application/backups.py` (new) | Names, what is cleared, and the order of the steps |
| `src/tankobox/infrastructure/backup_files.py` (new) | Folder, lock, copy, check, flush |
| `src/tankobox/infrastructure/db.py` | How the database compares with this version; the noted version |
| `src/tankobox/supervisor.py` | When it happens, and the words in the log |
| `entrypoint.sh` | Hands over `/config/backups` when it is a disk of its own |
| `tests/old_database.py` (new) | Makes a database of an older version, for pytest and for the container test |

---

### Task 1: Names, clearing and the order of the steps

**Files:**
- Create: `src/tankobox/application/ports/backups.py`, `src/tankobox/application/backups.py`
- Test: `tests/unit/test_backups.py`

**Interfaces:**
- Produces, in `application/ports/backups.py`:

```python
class BackupError(Exception): ...            # any reason why there is no backup
class NoRoom(BackupError):                   # .folder: Path, .needed: int | None, .free: int | None
class FolderUnusable(BackupError):           # .folder: Path, .reason: str
class FolderIsLink(FolderUnusable): ...
class DatabaseDamaged(BackupError): ...
class TooSlow(BackupError): ...
class Stopped(BackupError): ...
class AlreadyRunning(BackupError): ...

class BackupFiles(Protocol):
    def exclusive(self) -> AbstractContextManager[None]: ...  # makes the folder; AlreadyRunning
    def exists(self) -> bool: ...                             # the folder, and it is no link
    def names(self) -> list[str]: ...                         # every entry in the folder
    def make(self, name: str, revision: str) -> None: ...     # checked and flushed on return
    def remove(self, name: str) -> None: ...
```

- Produces, in `application/backups.py`:

```python
class Kind(StrEnum):
    UPGRADE = "upgrade"

@dataclass(frozen=True)
class Backup:
    at: datetime          # aware, UTC, whole seconds
    kind: Kind
    app_version: str
    revision: str
    number: int = 1
    @property
    def name(self) -> str: ...

def parse(name: str) -> Backup | None: ...
def superseded(made: Backup, others: Iterable[Backup], versions: int = 3) -> list[Backup]: ...

class Backups:
    def __init__(self, files: BackupFiles, now: Callable[[], datetime]) -> None: ...
    def tidy(self) -> None: ...
    def before_upgrade(self, app_version: str | None, revision: str) -> Backup: ...
```

- [ ] **Step 1: Write the failing tests of the rules**

```python
def made(day: int, revision: str, number: int = 1) -> Backup:
    return Backup(datetime(2026, 12, day, 3, 15, tzinfo=UTC), Kind.UPGRADE, "0.3.0", revision, number)

def test_a_name_says_when_why_and_which_versions() -> None:
    assert made(29, "0015").name == "2026-12-29T031500Z_upgrade_0.3.0_0015.db"
    assert made(29, "0015", 2).name == "2026-12-29T031500Z_upgrade_0.3.0_0015-2.db"

@pytest.mark.parametrize("backup", [made(29, "0015"), made(29, "0015", 2)])
def test_a_name_is_read_back(backup: Backup) -> None:
    assert parse(backup.name) == backup

@pytest.mark.parametrize("name", [
    "before-holiday.db", ".lock", "2026-12-29T031500Z_upgrade_0.3.0_0015.db.part",
    "2026-13-29T031500Z_upgrade_0.3.0_0015.db", "2026-12-29T031500Z_other_0.3.0_0015.db",
    "2026-12-29T031500Z_upgrade_0.3.0_0015.db\n", "2026-12-29T031500Z_upgrade_../x_0015.db",
])
def test_other_names_are_not_ours(name: str) -> None:
    assert parse(name) is None

def test_the_newest_of_each_of_the_last_three_versions_is_kept() -> None:
    others = [made(20, "0011"), made(21, "0012"), made(22, "0013"), made(23, "0013"), made(24, "0014")]
    assert set(superseded(made(29, "0014"), others)) == {
        made(20, "0011"), made(22, "0013"), made(24, "0014")
    }

def test_a_wrong_clock_never_clears_the_backup_just_made() -> None:
    now = Backup(datetime(1970, 1, 1, tzinfo=UTC), Kind.UPGRADE, "0.3.0", "0014")
    others = [made(20, "0011"), made(21, "0012"), made(22, "0013"), made(23, "0014")]
    assert set(superseded(now, others)) == {made(20, "0011"), made(23, "0014")}
```

- [ ] **Step 2: Write the failing tests of the order,** with a fake `BackupFiles` in the test file that keeps a list of calls and a `set` of names:

| Test | Asserts |
|---|---|
| `test_a_backup_is_made_and_then_older_ones_are_cleared` | Calls are `exclusive`, `make(name, "0014")`, then only `remove` calls; the return value's name is the one made |
| `test_nothing_is_cleared_when_the_backup_fails` | `make` raises `DatabaseDamaged`: it comes through, and there is no `remove` |
| `test_a_backup_that_cannot_be_cleared_is_still_a_backup` | `remove` raises `OSError`: `before_upgrade` returns, with one warning in the log |
| `test_a_name_that_is_taken_gets_a_number` | With `…_0014.db` and `…_0014-2.db` there, the name ends in `_0014-3.db` |
| `test_files_with_other_names_stay` | `before-holiday.db` is never given to `remove` |
| `test_a_version_that_is_none_or_strange_is_unknown` | For `None`, `""`, `"../../x"`, `"1_0"` and 65 letters: the name holds `_unknown_` |
| `test_tidying_removes_only_unfinished_backups` | Of `X.part`, `X.part-journal`, `X`, `notes.part` and `before-holiday.db`, where `X` is a name of ours, only the first two are removed |
| `test_tidying_leaves_everything_while_another_makes_a_backup` | `exclusive` raises `AlreadyRunning`: nothing raised or removed |
| `test_tidying_makes_no_folder` | `exists()` is false: `exclusive` is not called |

- [ ] **Step 3: Run them:** `uv run pytest tests/unit/test_backups.py -q`. Expected: FAIL, no module `tankobox.application.backups`.

- [ ] **Step 4: Implement both modules.** A version may be used in a name if it matches `[0-9A-Za-z.+-]{1,64}`, else it is `unknown`; a revision matches `[0-9a-z]{1,32}`. Match with `fullmatch`. `names()`, `make` and `remove` are called inside `exclusive()`. `tidy` logs an `OSError` or a `BackupError` as a warning and goes on, except `AlreadyRunning`, which it passes over in silence.

- [ ] **Step 5: Run** `uv run pytest tests/unit/test_backups.py tests/unit/test_layers.py -q`, `uv run mypy --strict src tests/memory_uow.py` and `uv run ruff check && uv run ruff format --check`. Expected: all pass.

- [ ] **Step 6: Commit:** `feat(backups): decide names and what is cleared`

---

### Task 2: Making a copy that can be trusted

**Files:**
- Create: `src/tankobox/infrastructure/backup_files.py`, `tests/old_database.py`
- Modify: `tests/integration/test_db.py` (its `migrate_to` moves to `tests/old_database.py`)
- Test: `tests/integration/test_backup_files.py`

**Interfaces:**
- Consumes: the port and its errors from Task 1.
- Produces:

```python
class DiskBackupFiles:   # implements BackupFiles
    def __init__(
        self, folder: Path, database: Path,
        should_stop: Callable[[], bool] = lambda: False,
        seconds: float = 600.0,
    ) -> None: ...

def is_damage(error: BaseException | None) -> bool: ...  # SQLITE_CORRUPT or SQLITE_NOTADB
```

- Produces, in `tests/old_database.py`: `migrate_to(engine: Engine, revision: str) -> None`, and `python old_database.py <path> <revision>` for the container test, which also adds one library named `Kept` and says nothing.

- [ ] **Step 1: Write the failing tests.** The fixture `old` is a database at `0014` with one library, made by `migrate_to`. `NAME = "2026-12-29T031500Z_upgrade_0.2.0_0014.db"`.

| Test | Given | Asserts |
|---|---|---|
| `test_a_backup_holds_what_the_database_holds` | A row committed by a connection that is still open, so that it is only in the `-wal` | The backup has it; `alembic_version` is `0014`; no `.part`, `-wal` or `-journal` is left |
| `test_only_the_owner_can_read_it` | umask 0 | Folder `0o700`, backup and `.lock` `0o600` |
| `test_a_folder_that_is_there_keeps_its_permission` | `backups` at `0o755` | Still `0o755` |
| `test_a_linked_folder_is_refused` | `backups` links to another folder | `FolderIsLink` from `exclusive()`; `exists()` is false; nothing in the other folder |
| `test_a_folder_that_cannot_be_written_is_named` (not as root) | `backups` at `0o500` | `FolderUnusable`, `.folder` is it |
| `test_too_little_room_is_found_before_copying` | `shutil.disk_usage` says one byte less than database + `-wal` + 100,000,000 | `NoRoom` with `.needed` and `.free`; no `.part` was made |
| `test_exactly_enough_room_is_enough` | The same, with that byte | A backup |
| `test_a_disk_that_fills_up_meanwhile_is_no_room` | `_copy` raises an `sqlite3.OperationalError` whose `sqlite_errorcode` is `SQLITE_FULL`, and leaves `.part` and `.part-journal` | `NoRoom`; both are gone |
| `test_a_damaged_database_gives_no_backup` | Pages 5 to 20 overwritten with noise | `DatabaseDamaged`; nothing named `NAME` or `.part` |
| `test_a_copy_that_is_an_empty_database_is_refused` | `_copy` replaced by one that writes an empty database | `BackupError`; no `NAME`. SQLite's own check passes it |
| `test_a_copy_of_another_version_is_refused` | `make(NAME, "0013")` | `BackupError`; no `NAME` |
| `test_a_copy_that_takes_too_long_is_stopped` | `seconds=0.0` | `TooSlow`; no `.part` |
| `test_a_copy_stops_when_told_to` | `should_stop` returns true | `Stopped`; no `.part` |
| `test_one_backup_at_a_time` | A second `DiskBackupFiles` inside the first's `exclusive()` | `AlreadyRunning`; possible again afterwards |
| `test_a_lock_left_by_a_dead_process_holds_nothing_up` | `.lock` exists | `exclusive()` works |
| `test_it_is_flushed_before_and_after_it_gets_its_name` | `os.fsync` and `os.rename` recorded, with the path behind each descriptor from `os.fstat` | The order is: file, rename, folder |
| `test_a_failed_flush_is_a_failed_backup` | `os.fsync` raises `OSError(EIO)` | `BackupError`; no `NAME` |

- [ ] **Step 2: Run them:** `uv run pytest tests/integration/test_backup_files.py -q`. Expected: FAIL, no module `tankobox.infrastructure.backup_files`.

- [ ] **Step 3: Implement.** What the tests leave open:
  - `exclusive()`: refuse a link, `mkdir(mode=0o700)` if missing and then flush the parent folder, open `.lock` with `O_CREAT | O_RDWR | O_NOFOLLOW`, `0o600`, and take `fcntl.flock(LOCK_EX | LOCK_NB)`. The file stays. `ENOSPC` and `EDQUOT` anywhere are `NoRoom`; another `OSError` here is `FolderUnusable` with its `strerror`.
  - `make`: room, then the `.part` file with `O_CREAT | O_EXCL | O_WRONLY`, `0o600`, then `_copy(part)`, then the check, then flush, rename, flush.
  - `_copy(self, part: Path) -> None`: a `sqlite3` connection of its own with `isolation_level=None` and `VACUUM INTO ?`. Set a progress handler every 1,000 steps on this connection and on the one that checks, with one deadline for both. On `SQLITE_INTERRUPT`, `should_stop()` tells `Stopped` from `TooSlow`.
  - The check opens the copy with `mode=ro` and `trusted_schema=OFF`: `PRAGMA quick_check(1)` is `ok`, `alembic_version` holds only `revision`, and the tables `library`, `comic` and `setting` exist.
  - Compare result codes with `error.sqlite_errorcode & 0xFF`.
  - `finally` removes `.part` and `.part-journal`. A failure there must not hide the first one.

- [ ] **Step 4: Run** `uv run pytest tests/integration/test_backup_files.py tests/integration/test_db.py tests/unit/test_backups.py -q`, mypy and ruff as in Task 1. Expected: all pass.

- [ ] **Step 5: Commit:** `feat(backups): make a checked copy of the database`

---

### Task 3: No upgrade without a backup

**Files:**
- Modify: `src/tankobox/infrastructure/db.py`, `src/tankobox/supervisor.py`
- Test: `tests/unit/test_supervisor.py`, `tests/integration/test_db.py`

**Interfaces:**
- Consumes: `Backups`, `DiskBackupFiles`, `is_damage`, `migrate_to`.
- Produces, in `db.py`:

```python
@dataclass(frozen=True)
class SchemaState:
    revision: str | None   # None for a new database
    newest: str
    known: bool            # False if a newer Tankobox made it; True for a new database
    @property
    def behind(self) -> bool: ...   # known, not None, and not the newest

def schema_state(engine: Engine) -> SchemaState: ...
def noted_app_version(engine: Engine) -> str | None: ...
def note_app_version(engine: Engine, version: str) -> None: ...   # writes only if it differs
```

  The key in `setting` is `app_version`. `_upgrade_database(settings, received: list[int]) -> bool` in `supervisor.py`.

- [ ] **Step 1: Write the failing tests of `db.py`:** `schema_state` for a new database (`None`, known, not behind), at `0014` (behind), after `upgrade()` (not behind), and with `version_num` set to `9999` (not known, not behind). `noted_app_version` is `None` before the first note, and for a database that has no `setting` table. A second note of the same version changes nothing: `PRAGMA data_version`, read by another connection, stays the same.

- [ ] **Step 2: Write the failing tests of `serve`,** with the fixtures `folders` and `supervised`. `backups(folders)` lists `config/backups/*.db`.

| Test | Asserts |
|---|---|
| `test_a_new_database_gets_no_backup` | `serve()` is 0; there is no `backups` folder |
| `test_a_database_that_is_up_to_date_gets_no_backup` | The same after a second `serve()` |
| `test_an_older_database_is_backed_up_before_it_is_upgraded` | At `0014`: 0; one backup, at `0014`, named `_unknown_0014.db`; the database is at the newest |
| `test_the_backup_is_named_after_the_version_that_used_the_database` | With `app_version` `0.2.0` noted: `_0.2.0_0014.db`; afterwards the note is `version("tankobox")` |
| `test_no_upgrade_without_a_backup` | For each error below: 1; the database is still at `0014`; `supervised == []`; one ERROR line, with the words given and no `exception` |
| `test_a_failed_upgrade_leaves_its_backup` | `supervisor.upgrade` raises: 1; the backup is there. A second try leaves one, not two |
| `test_being_told_to_stop_during_the_backup_is_not_a_failure` | `make` puts a signal in `received` and raises `Stopped`: 0; still at `0014`; no ERROR line |
| `test_a_newer_database_is_explained` | `version_num` `9999`: 1; one ERROR line and no `exception`; nothing in `backups` |
| `test_a_version_that_cannot_be_noted_does_not_stop_the_server` | `note_app_version` raises `OperationalError`: 0; `supervised`; one WARNING |
| `test_an_unfinished_backup_is_removed_at_start` | A `.part` of ours, and a database that is up to date: gone |

- [ ] **Step 3: Run both files.** Expected: the new tests FAIL (`schema_state` can't be imported; no backup is made).

- [ ] **Step 4: Implement.** `upgrade` and `schema_state` share the building of the Alembic `Config`. Read the heads with `MigrationContext.get_current_heads()` and `ScriptDirectory.get_heads()`, and what is known with `walk_revisions()`. The order in `_upgrade_database`: `_config_problem`, `tidy`, `schema_state`, newer or behind, `upgrade`, note. The backup's INFO lines are "Backing up the database before the upgrade" and "The database was backed up to %s". `serve` answers 0 when `received` is not empty, before it looks at whether the upgrade went well.

  `_backup_problem(error: BackupError) -> str` gives the words. Each is followed by: "The database was not upgraded and nothing was started. You can also go back to the version you had."

| Error | Words |
|---|---|
| `NoRoom` | "There is no room for a backup of the database on the disk that holds {folder}: it needs {needed} MB, and {free} MB is free. Free some space." Without the numbers if they are not known. Round `needed` up and `free` down |
| `FolderIsLink` | "{folder} is a link, so no backup is kept there. Put a folder in its place, or mount the other folder at {folder}." |
| `FolderUnusable` | "The database can't be backed up to {folder}: {reason}. If it has the wrong owner, run `sudo chown -R {uid}:{gid} config/backups`." The ids are those of `os.geteuid()` and `os.getegid()` |
| `DatabaseDamaged` | "The database is damaged. Do not upgrade it: put a backup in its place, as the guide says at {guide}." |
| `TooSlow` | "The backup of the database was not finished after 10 minutes, so it was stopped. The disk is very slow or does not answer." |
| `AlreadyRunning` | "Another Tankobox is backing up this database. Only one may use {config}." |
| Any other | "The database could not be backed up: {error}." |

  A database that is damaged so badly that its version can't be read (`is_damage(error.orig)`) gets the words of `DatabaseDamaged` as well, without "You can also go back".

  A newer database: "A newer Tankobox has upgraded this database, and this version can't use it. Nothing was started. Put the newer version back on the image line, or go back with a backup: {guide}."

  `{guide}` is `https://github.com/rgoshen/tankobox/blob/main/docs/user-guide.md#update-and-go-back`.

- [ ] **Step 5: Run** `uv run pytest tests/unit/test_supervisor.py tests/integration/test_db.py -q`, then `uv run pytest tests/unit -q` and `uv run pytest tests/integration -q` side by side, then mypy and ruff. Expected: all pass.

- [ ] **Step 6: Commit:** `feat(backups): back up the database before an upgrade`

---

### Task 4: In the container

**Files:**
- Modify: `entrypoint.sh`, `tests/e2e/test_container.sh`

**Interfaces:**
- Consumes: `tests/old_database.py <path> <revision>`; the helpers `start`, `healthy`, `logged`, `say`, `fail` of the script.

- [ ] **Step 1: Add the failing checks** before "the compose example starts as written". An old database is made in a volume `$RUN-old`, which `cleanup` also removes, by running `python /tests/old_database.py /config/tankobox.db 0014` in the image as root. All use `HARDENED`, `PUID=1234` and `PGID=2345`.

| `say` | Asserts |
|---|---|
| "a database from an older version is backed up before the upgrade" | Healthy; exactly one file matches `/config/backups/*_upgrade_unknown_0014.db`; `stat -c '%a %u %g'` gives `700 1234 2345` for the folder and `600 1234 2345` for the file |
| "that backup brings the old database back, by hand" | The guide's steps from Task 5, in the volume: stop, move `tankobox.db*` aside, copy the backup as root, start. Healthy; the library `Kept` is there; the database belongs to `1234:2345`; still one backup |
| "backups can be on a disk of their own" | A fresh old database, with `--tmpfs /config/backups:size=300m,mode=0755`, which belongs to root: healthy, one backup in it, and the folder belongs to `1234:2345` |
| "no upgrade without room for a backup" | `--tmpfs /config:size=60m`, with the old database made inside by `--entrypoint sh` before `exec entrypoint.sh tankobox serve`: it exits with 1; the log has "no room for a backup" and no `Traceback`; it ends within 30 s |

- [ ] **Step 2: Run** `bash tests/e2e/test_container.sh`. Expected: FAIL at "backups can be on a disk of their own", as the folder stays root's. The first two pass from Task 3.

- [ ] **Step 3: Change `entrypoint.sh`:** before the last `give`, hand over `/config/backups` with `give /config/backups -xdev` if it is a folder and not a link. The comment says why: `-xdev` stays off other disks, and this folder may be one.

- [ ] **Step 4: Run it again.** Expected: PASSED. Then once more with `TANKOBOX_PLATFORM=linux/amd64` if CI does not cover that.

- [ ] **Step 5: Commit:** `feat(container): hand over the backup folder when it is a disk of its own`

---

### Task 5: The documents, and a real way back

**Files:**
- Modify: `docs/user-guide.md`, `README.md`, `ARCHITECTURE.md`, `CLAUDE.md`, `AGENTS.md`, `docs/superpowers/specs/2026-12-22-tankobox-design.md` (section 7.9), `TODO.md`

- [ ] **Step 1: The guide.**
  - "Where the data is kept": `config/backups`, what is in it, that it is private (it holds titles and the password's hash), and that it may be a disk of its own, mounted at `/config/backups`.
  - "Back up and restore": `--exclude=config/backups` in the `tar` command, and why. A backup from before an upgrade is on the same disk, so it does not replace this one.
  - "Update, and go back": Tankobox keeps a copy before it upgrades the database, up to three, and does not upgrade if it can't. To go back, put the old version on the `image` line, then:

```bash
docker compose down
ls config/backups
mkdir config/before-going-back
mv config/tankobox.db* config/before-going-back/
cp config/backups/NAME.db config/tankobox.db
docker compose up -d
```

  - After it: the name says when the backup was made and which version had used the database, or `unknown` if that was 0.2.0 or older. Go back to that version, or to a later one from before the upgrade. `sudo` if `PUID` is not you. What you did since is lost. A comic renamed since is still followed, but if another comic has been put at its old name, that one takes its progress. Remove `before-going-back` once all is well.
  - The way with `tar` stays, for someone whose backup is older.

- [ ] **Step 2: The other documents.** README: "there is no built-in backup yet" becomes that a copy is kept before each upgrade, but that daily backups are not built, so back it up yourself. `ARCHITECTURE.md`: one paragraph on why an upgrade stops without a backup. Section 7.9: a line that points to the backup design. `CLAUDE.md` and `AGENTS.md`, the same words in both, under "Database changes": the backup comes before `upgrade()`, only `serve` upgrades, everything that writes in `backups` holds the lock, and only names of ours are removed.

- [ ] **Step 3: Go back for real, once, by hand.** In a new folder in the scratchpad, never with `data/`: start the published `0.1.1` (database `0013`) from `compose.example.yml` with another name and port, make an account and a library of invented comics, turn a page. Change to the new image: check the backup's name and the log. Follow the guide's words exactly to `0.1.1`: the account, the library and the page are there. Last, on a copy of that folder, set `version_num` to `9999` by hand and start the new image: the log has the one line about a newer Tankobox. Write what was seen in the pull request, and remove only these containers and folders.

- [ ] **Step 4: Run** `uv run pytest tests/unit -q`. Expected: all pass, `test_agents_file.py` too.

- [ ] **Step 5: Commit:** `docs: say how to go back after an upgrade`

---

### Task 6: Before the pull request

- [ ] **Step 1: Run as CI does,** the first two side by side: `uv run pytest --cov=tankobox --cov-fail-under=80`; mypy and ruff; then `bash tests/e2e/test_container.sh`. Changed code has at least 80% coverage.
- [ ] **Step 2: One reviewer (Opus) on the whole branch,** with this plan and the design. Fixes go into the same pull request.
- [ ] **Step 3: Open the pull request.** Its text says that issue 106 stays open.

## Not covered here

- A real power cut, a NAS and a slow disk. Nothing here can show what a disk loses.
- Daily backups, the page, and restoring from the app or by command: pull requests 2 to 4, each with its own plan.
