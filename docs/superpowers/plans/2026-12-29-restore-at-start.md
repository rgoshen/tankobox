# Restoring at Start Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `tankobox restore` puts a backup back, safely at every point where the power can fail, whether Tankobox is running, stopped or can't start.

**Architecture:** The command only writes a request, `/config/restore.json`. `tankobox serve` finds it at start or within a second, stops the web and worker processes, and has `application/restoring.py` do the restore through two ports: one for the request and the result, one for the databases. Everything that can fail is done to a copy, which one rename then puts in place.

**Tech Stack:** Python 3.14, `sqlite3` and `argparse` of the standard library, SQLAlchemy, Alembic 1.20, pytest, bash and Docker for the container test. No new dependency.

**Spec:** `docs/superpowers/specs/2026-12-29-database-backups-design.md`, "Restoring, step by step" to "On a new machine", and "Building it", pull request 3.

**Issue:** 106, part 3 of 4; it stays open. **Branch:** `feature/restore-at-start`. It starts from the branch of part 2, in the same worktree, without waiting for that to be merged. Its pull request goes to that branch, and to `develop` once part 2 is merged.

**Pull request title:** `feat: restore a backup with one command, also when Tankobox does not start`

**Needs:** parts 1 and 2 built (`docs/superpowers/plans/2026-12-29-backup-before-upgrade.md`, `docs/superpowers/plans/2026-12-29-daily-backups-page.md`), whose names are used here. Issues 96 and 98 are built at the same time in worktrees of their own, and may or may not be in `develop` yet. What this has to know of 96 is in Task 3. Never write the newest database version in a test; ask `schema_state(engine).newest`.

## Global Constraints

- No migration, no new route, no new setting, no new dependency. The page of part 2 gets one word for the new kind of backup, and nothing else.
- Only `tankobox serve` restores, and only while neither web nor worker runs. The command writes the request and nothing else.
- If any part of a process can't be killed, or anything else has the database open, the restore is cancelled and nothing has changed.
- `tankobox.db` is only ever replaced by one rename, of a copy that is closed, checked and flushed.
- The request comes before the upgrade at start, as an old version can't open a newer database.
- A request is tried three times. The try is counted before the processes are stopped. `docker stop` before the present database is closed gives the try back; after that the restore is finished first.
- Before a restore the present state is backed up: kind `restore`, 3 kept, named with the request's time, so that a repeat replaces it.
- A backup is doubtful: opened with `mode=ro&immutable=1` and `trusted_schema=OFF`, checked in full, and used only if this version knows its database version.
- Room: the present database, its `-wal`, the backup and 100 MB (100,000,000 bytes), counted for each disk.
- `restore.json`, `restore-result.json` and `tankobox.db.restoring` have permission 0600. No link is followed.
- A foreseen refusal is one line in the log, with no traceback, title or library path.
- `TODO.md` gets its entry before Task 1. Every commit has its `SUMMARY.md` entry first, and no co-author or AI lines. `CLAUDE.md` and `AGENTS.md` change together.

## Review Focus

Not named by the design, and likely to bite. Each has a test in the task given.

1. **A backup from before the first library.** Its table of highest ids has no useful numbers; the present ones must still count, or an id is used again (Task 3).
2. **The request can't be removed,** say `/config` has become read-only. Tankobox must start and not restore again each second (Task 4).
3. **The backup being restored is the oldest of its kind,** and a daily one is made between asking and restoring. It must not be cleared (Task 4).
4. **`restore.json` is empty, broken or edited by hand,** say with `../../x` as the name. It is removed, said in the log, and Tankobox starts (Task 2).
5. **A later migration adds a table or a library column,** and nobody thinks of restoring. A test must fail until someone decides what a restore does with it (Task 3).

## Decisions made here

- **Not restarted by a new list of processes.** `supervise` pauses inside its own loop. It then still knows of a process it could not kill, and never starts a second worker beside it.
- **`-wal` and `-shm` of a damaged database** are removed just before the rename, not when it is copied aside. The account in it is read in between, and may be only in the `-wal`.
- **An account in a damaged database** counts as readable if both tables can be read and the hash starts with `$argon2id$`.
- **No account at present** (a new machine): the backup's is used.
- **The result is also kept in the restored database,** under `restored` in `setting`. So it can be written again if the power fails right after the rename, and it holds the number the design asks for.
- **A present database that is missing or has no tables** has nothing to keep. One without a readable version but with tables is copied aside like a damaged one.
- **The command says times in the container's own time zone, and names it,** as that is often UTC.

**Tried for this plan,** on macOS and in a container with the image's SQLite 3.46.1, read-only and as an ordinary user:

- A prototype ended dead after each of 13 points (present database whole) and 14 points (partly damaged, and wholly damaged), then started again. Every one came to the same database as an undisturbed restore. With partial damage the present password was kept. Counting calls as Task 4 does, on macOS only, gave 22 and 23 points, also all the same, in 18 s.
- An upgrade with `trusted_schema=OFF` from four older versions, also with the search trigger. A progress handler stops an upgrade, which then has changed nothing.
- `mode=ro&immutable=1` leaves nothing beside a backup. `mode=ro` alone leaves `-wal` and `-shm`.
- `journal_mode=delete` is refused **at once** while another process has the database open; SQLite's busy timeout does not wait here. So the 2 s are a loop of our own.
- `supervise` with a pause, on macOS only: nothing alive during it, both started again after it, no second worker beside one that can't be killed, and the present tests of `supervise` still pass.

## Files

| File | For |
|---|---|
| `src/tankobox/supervisor.py` | The pause, and stopping that says whether everything is gone |
| `src/tankobox/application/ports/restore.py` (new) | Request, result, and what restoring needs from the disk |
| `src/tankobox/application/restoring.py` (new) | Asking, the order of the steps, tries |
| `src/tankobox/infrastructure/restore_notes.py` (new) | `restore.json` and `restore-result.json` |
| `src/tankobox/infrastructure/restore_database.py` (new) | Checking, copying, changing and swapping databases |
| `src/tankobox/application/backups.py` | The kind `restore`; what is in use is not cleared |
| `src/tankobox/restores.py` (new) | Puts `Restoring` together for `serve`, the command and, in part 4, the web process |
| `src/tankobox/cli.py` | `tankobox restore` |
| `tests/restore_process.py` (new) | A restore that ends dead at a chosen point |

---

### Task 1: A pause in which nothing runs

**Files:**
- Modify: `src/tankobox/supervisor.py`
- Test: `tests/unit/test_supervisor.py`

**Interfaces:**
- Produces:

```python
class Pause(Protocol):
    """Work that needs both processes gone. They are started again after it."""
    def wanted(self) -> bool: ...
    def run(self, stop_others: Callable[[], bool]) -> None: ...

def _stop(children: Sequence[_Child], stop_seconds: float) -> bool: ...  # whether all is gone
# supervise(..., received=None, pause: Pause | None = None) -> int
```

- [ ] **Step 1: Write the failing tests,** with the file's `command`, `pids`, `alive` and `all_gone`, and a small fake `Pause`:

| Test | Asserts |
|---|---|
| `test_nothing_runs_during_a_pause` | The worker has a grandchild that ignores SIGTERM. `stop_others()` is true; soon after it no process or grandchild is alive; web and worker are each started once more |
| `test_a_pause_is_told_what_cannot_be_killed` | `_group_gone` says no for 3 s, `_REAP_SECONDS` is 0.2: `stop_others()` is false; a second worker starts only once the first is gone |
| `test_a_signal_during_a_pause_starts_nothing_again` | SIGTERM inside `run`: `supervise` returns 0, one web process in all |
| `test_restarts_before_a_pause_do_not_count_after_it` | `max_restarts=1`, one restart before the pause and one after: it goes on |
| `test_a_pause_is_looked_for_once_a_second` | In 1.5 s, `wanted` is called two times |

- [ ] **Step 2: Run them:** `uv run pytest tests/unit/test_supervisor.py -q -k pause`. Expected: FAIL, `supervise` has no `pause`.
- [ ] **Step 3: Implement.** `_stop` sets `leftover` to `None` once its group is gone. After a pause each child's `restarts` is emptied and its `start_at` is 0; the same `_Child` objects stay in use. A pause is not looked for once a signal has arrived.
- [ ] **Step 4: Run** the whole file, mypy and ruff as in `CLAUDE.md`. Expected: all pass.
- [ ] **Step 5: Commit:** `feat(server): pause both processes for work that needs the database alone`

---

### Task 2: The request and the result

**Files:**
- Create: `src/tankobox/application/ports/restore.py`, `src/tankobox/infrastructure/restore_notes.py`
- Test: `tests/integration/test_restore_notes.py`

**Interfaces:**
- Produces, in `application/ports/restore.py`:

```python
@dataclass(frozen=True)
class Request:
    id: str                  # uuid4().hex
    name: str
    requested_at: datetime   # aware, UTC, whole seconds
    tries: int = 0

class Outcome(StrEnum):      # the codes the page will translate in part 4
    RESTORED = "restored"
    BACKUP_MISSING = "backup_missing"
    BACKUP_DAMAGED = "backup_damaged"
    BACKUP_NEWER = "backup_newer"
    DISK_FULL = "disk_full"
    STILL_RUNNING = "still_running"   # a process could not be killed
    STILL_OPEN = "still_open"         # something else has the database open
    GAVE_UP = "gave_up"
    FAILED = "failed"

@dataclass(frozen=True)
class Result:
    id: str
    name: str
    at: datetime
    outcome: Outcome
    signed_out: bool = False

class RestoreError(Exception): ...           # .outcome: Outcome
class AlreadyAsked(Exception): ...

class RestoreNotes(Protocol):
    def tidy(self) -> None: ...              # removes a half-written request or result
    def request(self) -> Request | None: ...
    def ask(self, request: Request) -> None: ...      # AlreadyAsked
    def count(self, request: Request) -> None: ...    # replaces the request, for its tries
    def finish(self, result: Result) -> None: ...     # writes the result, then removes the request
    def result(self) -> Result | None: ...
```

- Produces, in `infrastructure/restore_notes.py`: `class DiskRestoreNotes: def __init__(self, config_dir: Path) -> None`, with `result_text(result: Result) -> str` and `read_result(text: str) -> Result | None` beside it, as Task 3 stores the same JSON.

- [ ] **Step 1: Write the failing tests**

| Test | Asserts |
|---|---|
| `test_a_request_is_read_back` | Equal; the file has `0o600`, also with umask 0; no `.part` is left |
| `test_a_second_request_is_refused` | `AlreadyAsked`; the first is unchanged. The same while only `restore.json.part` is there |
| `test_of_eight_at_once_one_wins` | Eight threads: seven `AlreadyAsked` |
| `test_it_is_flushed_before_it_counts` | `os.fsync` and `os.rename` recorded: file, rename, folder |
| `test_a_broken_request_is_removed_and_said` | Each of `b""`, `b"{"`, `b"[]"`, tries as text, a name `parse` refuses, 5,000 bytes: `None`, the file is gone, one ERROR line |
| `test_a_link_is_not_followed` | `restore.json` links to another file: `None`; the link is gone, the other file is not |
| `test_finishing_leaves_the_result_and_no_request` | `result()` equals it; `request()` is `None` |
| `test_a_request_that_cannot_be_removed_is_not_seen_again` | `os.unlink` raises `EROFS`: `finish` raises nothing, `request()` is `None` from then on in this object, one ERROR line |
| `test_a_result_that_cannot_be_written_still_ends_the_request` | `ENOSPC`: one WARNING, the request is gone |

- [ ] **Step 2: Run them:** `uv run pytest tests/integration/test_restore_notes.py -q`. Expected: FAIL, no such module.
- [ ] **Step 3: Implement.** Everything is written to `NAME.part` made with `O_CREAT | O_EXCL | O_NOFOLLOW`, flushed, then renamed. `ask` looks for `restore.json` after it has made `.part`, so that two can't both win. Read at most 4,096 bytes with `O_NOFOLLOW`.
- [ ] **Step 4: Run** the same, `tests/unit/test_layers.py`, mypy and ruff. Expected: all pass.
- [ ] **Step 5: Commit:** `feat(backups): keep a request to restore, and its result`

---

### Task 3: The databases

**Files:**
- Create: `src/tankobox/infrastructure/restore_database.py`
- Modify: `src/tankobox/application/ports/restore.py`
- Test: `tests/integration/test_restore_database.py`

**Interfaces:**
- Consumes: Task 2; `is_damage`, `DiskBackupFiles.path`, `NoRoom`, `Stopped`, `known_revisions`, `noted_app_version`, `upgrade`; `migrate_to` in tests.
- Produces, in the port:

```python
@dataclass(frozen=True)
class Present:
    revision: str | None     # None: nothing to keep, or damaged
    app_version: str | None
    damaged: bool
    restored: Result | None  # what it says about the restore it came from

class RestoreDatabase(Protocol):
    def tidy(self) -> None: ...                       # an unfinished copy, and what is beside it
    def check(self, name: str) -> None: ...           # RestoreError: missing, damaged or newer
    def room(self, name: str) -> None: ...            # NoRoom
    def present(self) -> Present: ...
    def keep_damaged(self, at: datetime) -> None: ... # to backups/damaged-<time>, once for each time
    def prepare(self, name: str, result: Result) -> Result: ...  # with signed_out filled in
    def close_present(self) -> None: ...              # RestoreError(STILL_OPEN)
    def swap(self) -> None: ...
```

- Produces: `DiskRestoreDatabase(database: Path, backups: DiskBackupFiles, app_version: str, should_stop: Callable[[], bool] = lambda: False)`.

What `prepare` does with each part of the backup, in one transaction in the copy. The columns of issue 96 (`library.left_out_names`, `library.scans`, `comic.left_scan`, `comic.kept_apart_id`) are there only once it is in `develop`. Until then leave them out. When `develop` with issue 96 is merged into this branch, `test_everything_a_restore_could_meet_has_been_decided` fails until `left_out_names` is emptied and `scans` is kept, as the table says:

| Part | After it |
|---|---|
| `library`, `comic`, `comic_field`, `reading_progress`, `comic_read`, the search tables | As in the backup, but for the columns below. So `library.scans`, `comic.left_scan` and `comic.kept_apart_id` of issue 96 stay as they are |
| `job`, `job_item`, `library_check` | Emptied |
| `library.pending_missing`, `waiting_ids`, `approved_ids` | `0`, `[]`, `[]` |
| `library.unread_files`, `library.left_out_names` (both JSON objects; the second is from issue 96) | `{}`, as `SqliteFolderChanges.move` does |
| `library.just_moved` | True for every library |
| `admin`, `session` | The present ones, if they can be read and have the columns this version knows. Else the backup's `admin`, and no `session`: `signed_out` |
| `sqlite_sequence` | For each name, the higher number of the two. A missing row is added |
| `setting` | As in the backup, without `daily_backup_problem` and `worker_heartbeat`. `app_version` is this version, `restored` is the result |

- [ ] **Step 1: Write the failing tests of checking and of the copy.** The fixture has a present database at the newest version and a backup at `0013`, both with an account, a library, comics and progress of their own.

| Test | Asserts |
|---|---|
| `test_a_good_backup_passes_and_is_left_alone` | No error; nothing new in `backups`; its bytes are the same |
| `test_a_backup_that_cannot_be_used` | A missing file or a link: `BACKUP_MISSING`. Noise in the middle, a wrong header, an empty database, a database without our tables: `BACKUP_DAMAGED`. Version `9999`: `BACKUP_NEWER` |
| `test_the_restored_database_is_the_backup_upgraded` | Progress as in the backup; the version is the newest; `PRAGMA integrity_check` is `ok`; each library is just moved |
| `test_the_account_stays_as_it_is_now` | The present username, hash and sessions; `signed_out` is false |
| `test_the_account_of_the_backup_is_used_when_the_present_one_cannot_be` | No present database; no admin in it; a column missing from `session`; a hash that is not Argon2; noise over all but the first page: the backup's admin, no session, `signed_out` |
| `test_the_account_of_a_partly_damaged_database_stays` | Noise only over `comic_field`: the present hash, which was only in the `-wal` |
| `test_no_id_is_used_again` | Present highest comic 90, library 7, check 4; backup 5, 1, 0: a new comic gets 91, a new library 8, a new check 5. The same for a backup from before the first library, and with its rows of `sqlite_sequence` deleted |
| `test_old_work_and_old_answers_are_emptied` | Every row of the table above, with a value set in the backup before |
| `test_everything_a_restore_could_meet_has_been_decided` | All table names of `Base.metadata`, and all columns of `library`, are in one of the lists in the test: kept, emptied or set. The message says to decide it here and in `restore_database.py` |
| `test_the_copy_is_closed_and_flushed` | Journal mode `delete`, no `-wal` or `-shm` beside it, `0o600`, and `os.fsync` was called on it last |
| `test_a_restore_stops_when_told_to` | `should_stop` turns true during the upgrade: `Stopped` |

- [ ] **Step 2: Write the failing tests of the swap:**

| Test | Asserts |
|---|---|
| `test_a_database_that_is_open_elsewhere_is_not_replaced` | Another process has it open through `make_engine`: `STILL_OPEN` after 2 to 3 s; its data is all there |
| `test_a_database_that_is_closed_within_two_seconds_is` | Held for 0.5 s: no error, no `-wal`, no `-shm` |
| `test_the_swap_is_one_rename_and_a_flush` | Recorded: rename of `tankobox.db.restoring` to `tankobox.db`, then the folder's flush. A `-wal` of a damaged database is gone before the rename |
| `test_a_linked_database_stays_a_link` | `tankobox.db` links to a file in another folder: that file is replaced, with the copy made beside it |
| `test_a_damaged_database_is_kept_aside_once` | `keep_damaged(at)` twice, the second after the database was changed: the first copy stays, with its `-wal`. A later `at` replaces it. A `.part` folder left behind does not count |
| `test_a_database_without_tables_has_nothing_to_keep` | Missing, or empty: revision `None`, not damaged. With tables but no version: damaged |
| `test_room_is_counted_for_each_disk` | `shutil.disk_usage` and `st_dev` replaced. One disk: present, `-wal`, backup and 100,000,000 bytes are just enough, one less is `NoRoom`. Two: each its own part and 100,000,000 bytes |

- [ ] **Step 3: Run them:** `uv run pytest tests/integration/test_restore_database.py -q`. Expected: FAIL, no such module.
- [ ] **Step 4: Implement.** What the tests leave open:
  - `check`: `PRAGMA integrity_check(1)`, then what part 1 checks in a copy, then `known_revisions()`. A progress handler asks `should_stop`.
  - `prepare`: copy the file, `upgrade()` with an engine whose connections also get `trusted_schema=OFF` and the progress handler (`event.listen(engine, "connect", …)`, as `db.py` does), then the changes with a plain `sqlite3` connection. Read the present database with `mode=ro` and never attach one to the other. Then `journal_mode=delete`, close, `PRAGMA quick_check(1)` with `immutable=1`, flush.
  - `close_present`: try `PRAGMA journal_mode=delete` with a new connection and `timeout=0` every 50 ms for 2 s, and take only the answer `delete`. Not asked of a damaged or missing database.
  - `tidy` also removes `backups/damaged-*.part`.
- [ ] **Step 5: Run** the same, mypy and ruff. Expected: all pass.
- [ ] **Step 6: Commit:** `feat(backups): make a database from a backup and put it in place`

---

### Task 4: The order of the steps, and power that fails

**Files:**
- Create: `src/tankobox/application/restoring.py`, `src/tankobox/restores.py`, `tests/restore_process.py`
- Modify: `src/tankobox/application/backups.py`, `src/tankobox/supervisor.py`, `src/tankobox/web/app.py`, `src/tankobox/worker/main.py` (both pass `in_use`), `web/src/strings.ts`, `web/src/api-types.ts` (generated)
- Test: `web/src/backups.test.tsx`, `tests/unit/test_restoring.py`, `tests/unit/test_backups.py`, `tests/unit/test_supervisor.py`, `tests/integration/test_restore_power.py`, `tests/integration/test_scanning.py`

**Interfaces:**
- Consumes: Tasks 1 to 3.
- Produces:

```python
# application/backups.py
#   Kind.RESTORE = "restore", kept 3
#   Backups(files, now, in_use: Callable[[], str | None] = lambda: None)  # never cleared
    def before_restore(self, at: datetime, app_version: str | None, revision: str) -> Backup: ...

# application/restoring.py
class Restoring:                              # is a supervisor.Pause
    def __init__(self, notes: RestoreNotes, database: RestoreDatabase, backups: Backups,
                 now: Callable[[], datetime]) -> None: ...
    def tidy(self) -> None: ...
    def ask(self, name: str) -> Request: ...  # RestoreError, NoRoom, AlreadyAsked
    def wanted(self) -> bool: ...
    def run(self, stop_others: Callable[[], bool]) -> None: ...   # never raises
```

- Produces, in `restores.py`: `restoring_for(settings: Settings, should_stop: Callable[[], bool] = lambda: False) -> Restoring`.

- [ ] **Step 1: Write the failing tests of the order,** with fakes that note each call:

| Test | Asserts |
|---|---|
| `test_the_steps_come_in_this_order` | `present`, `count` (tries 1), `stop_others`, `check`, `room`, `present`, `before_restore`, `prepare`, `close_present`, `swap`, `finish` with `restored`. One INFO line at the start and one at the end, with the backup's name |
| `test_a_restore_that_was_finished_is_only_noted` | `present().restored.id` is the request's: only `finish`, with that result. Nothing is stopped |
| `test_a_damaged_database_is_kept_aside_instead` | `keep_damaged` in place of `before_restore`; `close_present` is not called |
| `test_with_nothing_to_keep_it_goes_on` | Revision `None`, not damaged: neither of the two |
| `test_each_refusal_changes_nothing_and_says_why` | `stop_others` false, each `RestoreError`, `NoRoom`, `AlreadyRunning`, any `BackupError`, an `OSError` from `prepare`: no `swap`; the outcome is `still_running`, its own, `disk_full`, `still_open`, `failed`, `failed`. One ERROR line; a traceback only for the last |
| `test_the_fourth_try_gives_up` | A request with tries 3: `gave_up`, and nothing is stopped or checked |
| `test_a_try_that_cannot_be_counted_is_not_made` | `count` raises `OSError(ENOSPC)`: `disk_full`, nothing stopped |
| `test_being_told_to_stop_gives_the_try_back` | `Stopped` from each step before `close_present`: `count` again with one less, no `finish` |
| `test_a_fault_after_the_swap_is_still_a_restore` | `swap` raises after the rename, so `present().restored` is ours: the outcome is `restored` |
| `test_asking_checks_first` | `ask` calls `check` and `room` before `notes.ask`; the time has whole seconds |
| `test_the_backup_in_use_is_not_cleared` (in `test_backups.py`) | For daily, manual and restore: the oldest is in use, and one too many is made: it stays |
| `test_a_repeat_replaces_the_backup_before_a_restore` (there too) | Twice with the same `at`: one name, no `-2` |

- [ ] **Step 2: Write the failing tests of `serve`:**

| Test | Asserts |
|---|---|
| `test_a_restore_comes_before_the_upgrade` | Present version `9999`, a request for a good backup: `serve()` is 0, the database is at the newest version, no line about a newer Tankobox |
| `test_a_refused_restore_starts_what_was_there` | A damaged backup: the present data, both processes supervised, the result says `backup_damaged` |
| `test_told_to_stop_during_a_restore_at_start_starts_nothing` | 0; the request is still there with its old tries |
| `test_a_request_made_while_running_is_done_without_leaving` | `serving(folders, port)`, a request, then `healthy` again: the same `serve` process, new web and worker processes, the backup's data |

- [ ] **Step 3: Write the failing test of the power.** `restore_process.py <config> <n>` runs `Restoring.run(lambda: True)` and ends itself with `os._exit(42)` right after the `n`th call of `os.fsync`, `os.rename`, `os.replace`, `os.unlink` or `sqlite3.connect`. `test_a_restore_that_ends_anywhere_comes_to_the_same_end`, for a present database that is whole and one that is damaged: for `n` = 1, 2, … until it no longer ends with 42, start from the same files, run it with `n`, then run it whole. Each time the database has the same rows as after an undisturbed restore, `integrity_check` is `ok`, the outcome is `restored`, no `.part`, `.restoring`, `-wal` or request is left, and `backups` holds one backup before a restore, or one `damaged-` folder. Compare rows without `setting.restored`.

- [ ] **Step 4: Write the failing test of the first scan** in `test_scanning.py`, with `Env`: a backup is made; then one comic is renamed, two swap names, one is deleted, and one is read further; restore. After `env.scan()`: the renamed one keeps its record; the two swapped ones have the progress that belongs to their pages, or none; nothing is marked missing without being asked about; no id is used twice.

- [ ] **Step 5: Give the new kind its words.** In `backups.test.tsx`, a backup of the kind `restore` is shown as "Before a restore". `pnpm --dir web gen:api`, then the entry in `strings.ts`.
- [ ] **Step 6: Run the Python files.** Expected: FAIL, no module `tankobox.application.restoring`.
- [ ] **Step 7: Implement.** In `_upgrade_database`: `_config_problem`, both `tidy`, `restoring.run(lambda: True)` if `wanted()`, then as before. `serve` gives `supervise` the same object as `pause`, with `should_stop=lambda: bool(received)`. The first `present()` comes before `count`, as a finished restore must not cost a try. In the messages for a newer and for a damaged database, the guide's address becomes the command:
  - "… Put the newer version back on the image line, or go back with a backup: docker compose run --rm tankobox tankobox restore"
  - "The database is damaged. Do not upgrade it: restore a backup with docker compose run --rm tankobox tankobox restore"
- [ ] **Step 8: Run** them again, `tests/unit`, mypy and ruff, and `pnpm --dir web test --run`, `typecheck` and `check:api`. Expected: all pass. If the power test takes over a minute, run its two cases side by side, not fewer points.
- [ ] **Step 9: Commit:** `feat(backups): restore a backup when asked to, at start or while running`

---

### Task 5: The command

**Files:**
- Modify: `src/tankobox/cli.py`
- Test: `tests/unit/test_cli.py`, `tests/integration/test_restore_command.py` (new), `tests/integration/test_reset_password.py`

**Interfaces:**
- Consumes: `restoring_for`, `Backups.listed`, `known_revisions`.
- Produces: `tankobox restore [NAME]`. `_take_on_the_database`, `_run_as` and `_cannot_write` take the command's name and what can't be done, so that each command has its own words.

```
Backups in /config/backups, with times in UTC:

  1  29 Dec 2026, 03:15  Daily                            47 MB
  2  27 Dec 2026, 18:02  Before the upgrade from 0.2.0    46 MB
  3  26 Dec 2026, 09:40  Made by a newer Tankobox, so this version can't use it

Reading progress, edits and libraries go back to how they were then. What you did since is lost,
but the present state is backed up first. Your comic files are not changed.
Number of the backup to restore, or nothing to stop:
```

- [ ] **Step 1: Write the failing tests**

| Test | Asserts |
|---|---|
| `test_a_number_asks_for_that_backup` | "2": the request has the second name; exit 0; it prints "Tankobox will restore this backup within a few seconds if it is running, or else when it starts. Its log says how it went." |
| `test_a_name_asks_nothing` | `restore NAME`: `input` is never called |
| `test_nothing_or_a_wrong_answer_changes_nothing` | `""`, `"0"`, `"9"`, `"x"`, the number of one that can't be used, Ctrl-C: exit 1, no request, a line that says so |
| `test_without_a_terminal_the_list_is_printed` | Not a terminal, no name: exit 1, the list, and "Give the name of one: tankobox restore NAME" |
| `test_a_backup_that_cannot_be_used_is_refused` | Unknown name, damaged, newer, no room, a request that is there already: exit 1, one line each, no traceback |
| `test_there_are_no_backups` | "There are no backups in {folder}." |
| `test_root_becomes_the_owner_first` | As `test_as_root_it_first_becomes_the_owner_of_the_database`; with no database, the owner of the configuration folder |
| `test_it_works_when_the_database_is_damaged_or_newer` | Noise as the database, and version `9999`: the request is written |
| `test_the_password_is_not_changed_before_a_restore` (in `test_reset_password.py`) | With a request: exit 1, "A backup is about to be restored. Try again when Tankobox is back." The hash is the same |

- [ ] **Step 2: Run them:** `uv run pytest tests/integration/test_restore_command.py tests/integration/test_reset_password.py tests/unit/test_cli.py -q`. Expected: the new ones FAIL.
- [ ] **Step 3: Implement.** Each entry of `_COMMANDS` may add arguments of its own. The refusal of `reset-password` comes after it became the owner and before it asks. No present test of `reset-password` changes its words.
- [ ] **Step 4: Run** the same, mypy and ruff. Expected: all pass.
- [ ] **Step 5: Commit:** `feat(cli): restore a backup with one command`

---

### Task 6: In the container, and the documents

**Files:**
- Modify: `tests/e2e/test_container.sh`, `docs/user-guide.md`, `README.md`, `ARCHITECTURE.md`, `CLAUDE.md`, `AGENTS.md`

- [ ] **Step 1: The container.** Add, with `HARDENED`, `PUID=1234`, `PGID=2345` and the volumes of part 1:

| `say` | Asserts |
|---|---|
| "a backup is restored by command, with the container not restarted" | Through `docker exec` (as root) with a name. The backup's library is back within 60 s; `StartedAt` and `RestartCount` are the same; `/config/restore-result.json` says `restored`; everything in `/config` belongs to `1234:2345`; `only_as` still holds; the session from before still works |
| "a database from a newer version is explained, and the command brings it back" | `version_num` set to `9999` in a stopped volume: the start fails, and the log has the command. `docker run --rm … tankobox restore NAME` on the same volume, then start: healthy, with the backup's library |
| "no restore without room for it" | `/config` on a tmpfs too small for two more copies: the command refuses in one line, and Tankobox goes on |

  Run `bash tests/e2e/test_container.sh`. Expected: PASSED.

- [ ] **Step 2: The guide's commands, for real, once.** In a new folder in the scratchpad, never with `data/`, with `compose.example.yml` under another name and port: `docker compose run --rm tankobox tankobox restore`, choosing by number, with Tankobox stopped, with it running, and with it failing at a newer database. Then the steps for a new machine below, in a second new folder. Write what was seen in the pull request, and remove only these containers and folders.

- [ ] **Step 3: The documents.**
  - Guide, "Update, and go back": the old version on the `image` line, then `docker compose run --rm tankobox tankobox restore`, choose "Before the upgrade from …", then `docker compose up -d`. The way by hand stays, for going back to 0.2.0 or any version without the command, with what it does not do.
  - Guide, "Back up and restore": what goes back and what stays (password and sign-ins); that the first scan asks about comics that are gone; three backups from before a restore; `damaged-…`. "On a new machine": start once and stop, copy the backup into `config/backups` under its own name, run the command, start, sign in with the old password, mount the libraries as before or use "Change folder".
  - README: one sentence on the command. `ARCHITECTURE.md`: why only `serve` restores, why the present database is closed with `journal_mode=delete`, and why the result is in both places.
  - `CLAUDE.md` and `AGENTS.md`: the command in "Commands"; only `serve` restores, before the upgrade; nothing else may open the database while there is a request; a new table or library column needs its line in the test that decides it; a new kind of backup is never cleared while in use.
- [ ] **Step 4: Run** `uv run pytest tests/unit -q`. Expected: all pass.
- [ ] **Step 5: Commit:** `test(e2e): restore a backup in the container`, then `docs: say how to restore a backup`

---

### Task 7: Before the pull request

- [ ] **Step 1: Run as CI does:** `uv run pytest --cov=tankobox --cov-fail-under=80`; mypy and ruff; `pnpm --dir web test --run`, `lint`, `typecheck`, `check:api`, `build`; `bash tests/e2e/test_container.sh`; `pnpm --dir web e2e --grep-invert @scale`. Changed code has at least 80% coverage.
- [ ] **Step 2: One reviewer (Opus) on the whole branch,** with this plan and the design. Ask it to look for a way to lose the present database, and for anything that opens it between the pause and the swap. Fixes go into the same pull request.
- [ ] **Step 3: Open the pull request.** Its text says that issue 106 stays open.

## Not covered here

- Restoring from the page: part 4.
- A real power cut, a NAS, and how long a real library takes. If a restore takes over 90 s, the health check says unhealthy; if something then restarts the container, the restore starts again.
