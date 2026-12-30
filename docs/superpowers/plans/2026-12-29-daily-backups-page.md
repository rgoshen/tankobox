# Daily Backups and Their Page Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Tankobox backs up its database every day by itself, and a page lists the backups, makes one now, lets you download them, and says when they have stopped.

**Architecture:** `application/backups.py` from part 1 gets two more kinds and the rules for what is due and what is late. The worker's heartbeat queues a job each hour, and the job decides whether a backup is due. The web process makes one on request, lists them and serves the files. No page or route restores anything yet.

**Tech Stack:** Python 3.14, FastAPI with Starlette's `FileResponse`, React 19 with TanStack Query and Router, Vitest, Playwright. No new dependency.

**Spec:** `docs/superpowers/specs/2026-12-29-database-backups-design.md`, "Building it", pull request 2.

**Issue:** 106, part 2 of 4; it stays open. **Branch:** `feature/daily-backups`. It starts from the branch of part 1, in the same worktree, without waiting for that to be merged. Its pull request goes to that branch, and to `develop` once part 1 is merged.

**Pull request title:** `feat: back up the database every day, and list, make and download backups in the app`

**Needs:** part 1 built (`docs/superpowers/plans/2026-12-29-backup-before-upgrade.md`), whose names are used here. Issues 96 and 98 are built at the same time in worktrees of their own, and may or may not be in `develop` yet. So never write the newest database version in a test; ask `schema_state(engine).newest`.

## Global Constraints

- No migration, no new setting, no new dependency. Nothing here restores: no Restore button, no result, no words about restoring.
- Kept: 14 daily and 5 made by you, each kind counted apart; before an upgrade as in part 1.
- A daily backup is due when the newest is over a day old or dated in the future. Looked at each hour, also at start.
- The heartbeat only queues the job. It never looks at the `backups` folder, as a slow disk there would make the worker look dead.
- Late: the newest daily backup is over two days old.
- A route takes a name, matches it against the pattern and the listing, and never takes a path.
- A foreseen failure is one line in the log, with no traceback, title or library path.
- UI text only in `web/src/strings.ts`, with ’ and … as there. WCAG 2.1 AA. Call the server only through `api()`; the download link is the one exception.
- After an API change: `pnpm --dir web gen:api`, and commit `api-types.ts`.
- `TODO.md` gets its entry before Task 1. Every commit has its `SUMMARY.md` entry first, and no co-author or AI lines. `CLAUDE.md` and `AGENTS.md` change together.

## Review Focus

Not named by the design, and likely to bite. Each has a test in the task given.

1. **The clock was once wrong, and a daily backup is dated 2030.** It must not make a new backup due every hour, which would push out all 14 good ones in half a day (Task 1).
2. **Daily backups never worked from the first day,** say because `backups` is a link. There is no "newest" to be two days old, but the person must still be told (Tasks 1 and 3).
3. **The disk is full, so even the reason can't be written down.** The job must not end in a traceback, and the page still warns by age (Task 2).
4. **A link in `backups` with a name like ours,** pointing at another file. It is not listed or downloaded (Task 3).
5. **Two presses, or two tabs, at once.** One backup, and one clear refusal (Task 3).

## Decisions made here

- **Future dates.** A daily backup dated after now counts neither for "due" nor for "late", and when clearing, those go before the others. So the next hour makes one, and then there is peace for a day. This keeps to the design's rule and closes gap 1 above.
- **None yet.** With no daily backup at all, it is late once a try has failed. Before the first try nothing is said.
- **The reason** is one word in the `setting` table, `daily_backup_problem`, removed by the next daily backup that works. "Another is being made" is not a problem and is not noted.
- **The words for a failed backup move** from `supervisor.py` to `src/tankobox/backup_words.py`, as the worker and the web process need them too.
- **A first start makes a daily backup** within seconds, as none is there. That is what the design says, and it proves early that it works.
- **An ended session on Download** shows as a failed download in the browser and leaves the page as it is. Tried in Chromium.

**The name of a backup before an upgrade:** its file name holds the version that *used* the database, which is also the one to go back to. The page writes "Before the upgrade from 0.2.0", or "Before an upgrade" if that version is unknown. It is one entry in `strings.ts`.

**Tried for this plan:** `FileResponse` through `create_app`: 200 with the right name and length, `Cache-Control: no-store` from our own layer, 401 without a session. A download started with Enter in Chromium, under our content security policy, with the session's cookie.

## Files

| File | For |
|---|---|
| `src/tankobox/application/backups.py`, `application/ports/backups.py` | Two more kinds, what is due and late, the listing |
| `src/tankobox/application/backup_job.py` (new) | The daily job |
| `src/tankobox/infrastructure/backup_files.py` | A backup's size and path |
| `src/tankobox/infrastructure/backup_repository.py` (new) | The noted reason |
| `src/tankobox/backup_words.py` (new) | Words for each failure, for the log |
| `src/tankobox/worker/main.py` | More than one schedule; the job |
| `src/tankobox/web/routes/backups.py` (new) | List, make, download |
| `web/src/routes/backups.tsx`, `web/src/components/BackupsLate.tsx` (new) | The page, and the line that is also on the home page |

---

### Task 1: What is due, late, kept and listed

**Files:**
- Modify: `src/tankobox/application/backups.py`, `src/tankobox/application/ports/backups.py`, `src/tankobox/infrastructure/backup_files.py`, `src/tankobox/infrastructure/db.py`
- Test: `tests/unit/test_backups.py`, `tests/integration/test_backup_files.py`, `tests/integration/test_db.py`

**Interfaces:**
- Consumes: `Kind`, `Backup`, `parse`, `superseded`, `Backups`, `BackupFiles`, `DiskBackupFiles` from part 1.
- Produces:

```python
# application/backups.py
class Kind(StrEnum):
    DAILY = "daily"
    UPGRADE = "upgrade"
    MANUAL = "manual"

KEPT = {Kind.DAILY: 14, Kind.MANUAL: 5}      # UPGRADE is counted by database version

@dataclass(frozen=True)
class Listed:
    backup: Backup
    size: int

def is_due(dailies: Iterable[Backup], now: datetime) -> bool: ...
def is_late(dailies: Iterable[Backup], now: datetime, problem: str | None) -> bool: ...
def problem_of(error: BackupError) -> str: ...
    # disk_full, folder_unusable, database_damaged, too_slow, else backup_failed

class Backups:                                # added to it
    def make(self, kind: Kind, app_version: str | None, revision: str) -> Backup: ...
    def daily(self, app_version: str | None, revision: str) -> Backup | None: ...  # None: not due
    def listed(self) -> list[Listed]: ...     # newest first; makes no folder

# application/ports/backups.py, in BackupFiles
    def size(self, name: str) -> int | None: ...   # None unless it is a file, and no link

# infrastructure/backup_files.py, in DiskBackupFiles
    def path(self, name: str) -> Path: ...

# infrastructure/db.py
def known_revisions() -> frozenset[str]: ...       # schema_state uses it too
```

`before_upgrade` stays, and calls `make(Kind.UPGRADE, …)`.

- [ ] **Step 1: Write the failing tests of the rules.** `daily(days, hours=0)` is a daily backup that long before `NOW`; a negative number is after it.

```python
@pytest.mark.parametrize("dailies, due", [
    ([], True),
    ([daily(0, 23)], False),
    ([daily(1)], False),                       # exactly a day: not over it
    ([daily(1, 1)], True),
    ([daily(-400)], True),                     # dated in the future
    ([daily(-400), daily(0, 1)], False),       # and one made since: no new one each hour
])
def test_when_a_daily_backup_is_due(dailies: list[Backup], due: bool) -> None:
    assert is_due(dailies, NOW) is due

@pytest.mark.parametrize("dailies, problem, late", [
    ([daily(2)], None, False), ([daily(2, 1)], None, True), ([daily(0, 1)], "disk_full", False),
    ([], None, False), ([], "folder_unusable", True), ([daily(-400), daily(3)], None, True),
])
def test_when_daily_backups_are_late(dailies: list[Backup], problem: str | None, late: bool) -> None:
    assert is_late(dailies, NOW, problem) is late
```

| Test | Asserts |
|---|---|
| `test_each_kind_is_counted_apart` | 20 daily, 7 manual and 3 upgrade ones, and a new daily: exactly the 7 oldest daily ones are superseded |
| `test_five_made_by_you_are_kept` | With 7 and a new one: the 3 oldest go |
| `test_backups_dated_in_the_future_go_first` | 14 dated in 2030 and a new one of today: the oldest of those in 2030 goes. At a clock of 1970, the new one stays |
| `test_a_daily_backup_that_is_not_due_takes_no_lock` | `daily()` is `None`; no `exclusive` among the calls |
| `test_the_list_is_newest_first_and_only_ours` | `before-holiday.db`, a folder with a name of ours and a name whose `size` is `None` are left out |
| `test_the_list_makes_no_folder` | `exists()` is false: `[]`, and no other call |

  In `test_backup_files.py`: `size` of a backup is its length in bytes, and `None` for a missing file, a folder and a link. In `test_db.py`: `known_revisions()` holds `0001` and `schema_state(engine).newest`.

- [ ] **Step 2: Run them:** `uv run pytest tests/unit/test_backups.py tests/integration/test_backup_files.py tests/integration/test_db.py -q`. Expected: FAIL, `is_due` can't be imported.
- [ ] **Step 3: Implement.** `superseded` looks only at others of `made.kind`; for a kind in `KEPT` it orders those not after `made.at` first, then by time, newest first. `size` uses `os.lstat`.
- [ ] **Step 4: Run** the same, `tests/unit/test_supervisor.py`, `uv run mypy --strict src tests/memory_uow.py` and `uv run ruff check && uv run ruff format --check`. Expected: all pass.
- [ ] **Step 5: Commit:** `feat(backups): decide when a daily backup is due and late`

---

### Task 2: The daily job

**Files:**
- Create: `src/tankobox/application/backup_job.py`, `src/tankobox/infrastructure/backup_repository.py`, `src/tankobox/backup_words.py`
- Modify: `src/tankobox/application/ports/backups.py`, `src/tankobox/infrastructure/unit_of_work.py`, `src/tankobox/worker/main.py`, `src/tankobox/supervisor.py`
- Test: `tests/integration/test_backup_job.py` (new), `tests/integration/test_jobs.py`, `tests/unit/test_supervisor.py`

**Interfaces:**
- Consumes: Task 1; `JobQueue`, `JobContext`, `JobStopped`, `Lane`; `Stopped`, `AlreadyRunning`.
- Produces:

```python
# application/ports/backups.py
class DailyBackupNote(Protocol):
    def problem(self) -> str | None: ...
    def note(self, problem: str | None) -> None: ...   # None removes it; writes only a change

class BackupRepositories(Protocol):
    @property
    def daily_backup(self) -> DailyBackupNote: ...

# application/backup_job.py
def queue_daily_backup(queue: JobQueue) -> None: ...   # kind and dedupe_key "backup", Lane.LONG

def back_up_daily(
    ctx: JobContext, payload: dict[str, Any], *,
    uow: UnitOfWork[BackupRepositories],
    backups_for: Callable[[Callable[[], bool]], Backups],   # given what says "stop"
    app_version: str, revision: str,
    explain: Callable[[BackupError], str],
) -> None: ...

# backup_words.py
def explain(error: BackupError) -> str: ...

# worker/main.py
@dataclass(frozen=True)
class Schedule:
    queue: Callable[[], object]
    interval: float
# Worker(..., schedules: Sequence[Schedule] = ()) replaces schedule and schedule_interval
```

- [ ] **Step 1: Write the failing tests of the schedules** in `test_jobs.py`. The two tests that pass `schedule=` now pass `schedules=[Schedule(schedule, 0.2)]`. Add `test_schedules_keep_their_own_time` (one of 0.05 s and one of 60 s: the first runs three times, the second once) and `test_a_schedule_that_fails_does_not_hold_up_the_next` (the first always raises: the second still runs at start).

- [ ] **Step 2: Write the failing tests of the job,** with a real database and folder:

| Test | Asserts |
|---|---|
| `test_the_first_run_makes_a_daily_backup` | One file, `_daily_<version>_<newest>.db`; the job is `done` |
| `test_a_run_an_hour_later_makes_none` | Still one |
| `test_a_failure_is_noted_and_the_next_success_clears_it` | `backups` is a link: `folder_unusable` is noted, one ERROR line, no `exception`. A folder in its place: a backup, and no note |
| `test_a_reason_that_cannot_be_noted_is_not_a_fault` | The write raises `DatabaseFull`: no exception leaves the job, one WARNING more |
| `test_another_backup_under_way_is_left_to_the_next_hour` | Inside another's `exclusive()`: no note, no ERROR; the job is `done` |
| `test_stopping_hands_the_job_back` | `backups_for` was given what `ctx.stopping` says; `Stopped` becomes `JobStopped`; no note |
| `test_the_worker_queues_a_backup_at_start` | `run()` in a process of its own, as the other tests of `run` do it: a daily backup appears |

- [ ] **Step 3: Run them:** `uv run pytest tests/integration/test_jobs.py tests/integration/test_backup_job.py -q`. Expected: FAIL, `Schedule` can't be imported.
- [ ] **Step 4: Implement.** `_run_schedule` becomes one call of `_attempt` for each schedule, each noted only once it has worked. `run` passes the scans' schedule as before and `Schedule(partial(queue_daily_backup, queue), 3600)`. `explain` is `_backup_problem` of part 1 without what `supervisor.py` adds after it; its words for `DatabaseDamaged` become "The database is damaged.", and `supervisor.py` adds the rest, so that its messages stay as part 1 wrote them. The job's line is "The daily backup was not made. " and those words.
- [ ] **Step 5: Run** the same with `tests/unit/test_supervisor.py`, `tests/unit/test_layers.py`, mypy and ruff. Expected: all pass, with no word of part 1's tests changed.
- [ ] **Step 6: Commit:** `feat(backups): back up the database every day`

---

### Task 3: The routes

**Files:**
- Create: `src/tankobox/web/routes/backups.py`
- Modify: `src/tankobox/web/app.py`, `web/src/api-types.ts` (generated)
- Test: `tests/integration/test_backups_api.py` (new)

**Interfaces:**
- Consumes: Tasks 1 and 2; `coded_errors`, `errors`, `require_admin` of `web/deps.py`.
- Produces: `app.state.backups: Backups`, `app.state.backup_files: DiskBackupFiles`, and

```python
class BackupItem(BaseModel):
    name: str
    made_at: datetime
    kind: Kind
    app_version: str | None     # None if unknown
    size: int
    usable: bool                # whether this version knows its database version

class BackupList(BaseModel):
    backups: list[BackupItem]   # newest first
    late: bool
    problem: str | None         # only when late
```

| Route | Function | Answers |
|---|---|---|
| `GET /api/backups` | `list_backups` | 200 `BackupList` |
| `POST /api/backups` | `make_backup` | 201 `BackupItem`; 409 `backup_running`, 507 `disk_full`, 500 `backup_failed`, 503 `shutting_down` |
| `GET /api/backups/{name}/file` | `download_backup` | The file, `application/vnd.sqlite3`, under its own name; 404 `backup_not_found` |

- [ ] **Step 1: Write the failing tests,** with a signed-in client as in `test_about_api.py`:

| Test | Asserts |
|---|---|
| `test_a_visitor_is_told_nothing` | 401 for all three |
| `test_a_backup_made_now_is_listed` | 201; `kind` is `manual`, `usable`, the size is the file's; the list holds the same item |
| `test_a_backup_of_a_newer_version_is_listed_as_not_usable` | A file named `…_daily_9.0.0_9999.db`: `usable` is false |
| `test_a_second_one_at_once_is_refused` | Inside another's `exclusive()`: 409 `backup_running` |
| `test_each_failure_has_its_code` | `make` raises `NoRoom`, `FolderIsLink`, `DatabaseDamaged`, `TooSlow`, `Stopped`: 507, 500, 500, 500, 503, with the codes above. One ERROR line for each but `Stopped`, no traceback |
| `test_the_file_is_what_was_backed_up` | The body opens as a database with the library in it; `content-disposition` is an attachment with the name; `cache-control` is `no-store` |
| `test_only_a_listed_name_is_served` | 404 for `before-holiday.db`, `.lock`, `..%2Ftankobox.db`, a name of ours that is gone, and one that is a link to `tankobox.db` |
| `test_late_backups_come_with_the_reason` | A daily file three days old and a noted `disk_full`: `late`, `disk_full`. The file one hour old: not late, and `problem` is null |
| `test_a_folder_that_cannot_be_read_is_late_and_says_so` (not as root) | `backups` at 0: 200, `[]`, `late`, `folder_unusable` |

- [ ] **Step 2: Run them:** `uv run pytest tests/integration/test_backups_api.py -q`. Expected: FAIL with 404s.
- [ ] **Step 3: Implement.** Plain `def` routes, so that they run in the thread pool. `should_stop` is `lambda: app.state.events.stopping`, which the signal sets. `BackupError` gets an exception handler in `create_app`, beside the three there. The download finds the name in `backups.listed()` and only then asks for its path.
- [ ] **Step 4: Run** the same, mypy, ruff, `pnpm --dir web gen:api` and `pnpm --dir web check:api`. Expected: all pass.
- [ ] **Step 5: Commit:** `feat(api): list, make and download backups`

---

### Task 4: The page, and the line on the home page

**Files:**
- Create: `web/src/routes/backups.tsx`, `web/src/components/BackupsLate.tsx`, `web/src/size.ts`, `web/src/backups.test.tsx`
- Modify: `web/src/router.tsx` (path `/backups`, under `shellRoute`), `web/src/queries.ts`, `web/src/strings.ts`, `web/src/styles.css`, `web/src/routes/library.tsx`, `web/src/routes/comic.tsx` (its `bytes` moves to `size.ts`), `web/src/test/server.ts`

**Interfaces:**
- Produces: `backupsQuery` with the key `['backups']`; `Backups` (the page); `BackupsLate({ list }: { list: BackupList })`; `strings.backups`; `bytes(size: number): string`; `backup(changes)` and `Server.backups: BackupList` in `test/server.ts`, answered at `GET /api/backups`.

The words, all in `strings.backups`:

| Where | Words |
|---|---|
| Title and link | Backups |
| Under it | Tankobox backs up its database every day and before each upgrade. Your comics are not in it. |
| | Backups are on the same disk as Tankobox. Download one now and then and keep it elsewhere. |
| | A backup holds titles, folder names and your password in hashed form, so keep it private. |
| Button | Back up now · Backing up… · then the status "Backed up." |
| No backups | There are no backups yet. |
| Kinds | Daily · Before the upgrade from {version} · Before an upgrade · Made by you |
| Time | Today, {time} · {date}, {time} |
| Download | Download, then hidden from view: "the backup of {time}" |
| Not usable | Made by a newer Tankobox. Update Tankobox to use it. |
| Late | The newest daily backup is over two days old. · with none at all: No daily backup could be made yet. |
| `disk_full` | There is not enough room for a backup. Free some space on the disk that holds “config”. |
| `folder_unusable` | Tankobox can’t use the folder config/backups. The log says what to do. |
| `database_damaged` | Tankobox’s database is damaged. The log says more. |
| `too_slow` | The disk is very slow or does not answer. |
| `backup_failed`, noted | The log says why. |
| `backup_running` | A backup is being made already. Try again in a moment. |
| `backup_failed`, on the button | The backup could not be made. The log says why. |

- [ ] **Step 1: Write the failing tests** in `backups.test.tsx`:

| Test | Asserts |
|---|---|
| `the home page links to the backups` | A link "Backups" beside the version; it opens the page, whose heading has the focus |
| `each backup says when, why and how large` | Three rows in the server's order, with "Today, …", the kind and the size; no button or link named "Restore" |
| `a backup can be downloaded` | A link named "Download the backup of …", `href="/api/backups/<name>/file"`, with `download`; the name is encoded |
| `one made by a newer version says so` | The words above, and its Download is still there |
| `a backup can be made now` | One POST; the button waits with `aria-disabled` and keeps the focus; then the status and the new row |
| `a second press while it waits does nothing` | One POST |
| `a refusal is said, and the list stays` | 409, 507 and 500: an `alert` with the words above |
| `late backups are said on both pages, with the reason` | On `/` and `/backups`; on `/` it holds a link to the page. Not late: nowhere |
| `a home page without an answer about backups says nothing of them` | 500 there: libraries are shown, no alert |

  Each view ends with `expectNoViolations()`.

- [ ] **Step 2: Run them:** `pnpm --dir web test --run backups`. Expected: FAIL, the page is not found.
- [ ] **Step 3: Implement.** The list is a `ul`. `BackupsLate` is a `p` with the class `notice`. "Today" goes by the browser's own day, and times by `Intl.DateTimeFormat(undefined, …)` with `dateStyle: 'medium'` and `timeStyle: 'short'`. The page asks again when it opens (`staleTime` stays 0). `disk_full` here has other words than `strings.errors.codes`, so the page looks in its own list first, then in `errorText`.
- [ ] **Step 4: Run** `pnpm --dir web test --run`, `lint`, `typecheck` and `build`. Expected: all pass.
- [ ] **Step 5: Commit:** `feat(web): show, make and download backups`

---

### Task 5: In the container and the browser, and the documents

**Files:**
- Create: `tests/e2e/backups.spec.ts`
- Modify: `tests/e2e/test_container.sh`, `tests/e2e/accessibility.spec.ts`, `docs/user-guide.md`, `README.md`, `ARCHITECTURE.md`, `CLAUDE.md`, `AGENTS.md`

- [ ] **Step 1: The container.** A started Tankobox now makes a daily backup too, so let every check of part 1 that counts backups count `*_upgrade_*` only. Add, before "stopping when idle", `say "a daily backup is made by itself"`: within 60 s exactly one `/config/backups/*_daily_*.db`, `600 1234 2345`. Run `bash tests/e2e/test_container.sh`. Expected: PASSED.
- [ ] **Step 2: The browser,** by keyboard only: `backups are made and downloaded by keyboard`. From the home page: focus the link "Backups", Enter; focus "Back up now", Enter; wait for "Backed up." and a row "Made by you"; focus its Download, and wait for the `download` event while pressing Enter. The saved file begins with `SQLite format 3` and its suggested name ends in `.db`. At 320 px nothing is cut (`cut` of `web/e2e/measure.ts`) and the page does not scroll sideways. Add the page to `accessibility.spec.ts` as `backups`.
- [ ] **Step 3: Run** `pnpm --dir web e2e --grep-invert @scale backups accessibility`. Expected: passes in all three browsers.
- [ ] **Step 4: The documents.** Guide, "Back up and restore": what is made by itself and when, how many are kept, about 1.2 GB at 20,000 comics, the page, that a backup on the same disk does not help when the disk fails, and going back by hand as part 1 wrote it, for any backup in the list. README: the sentence about backups under the table of settings. `ARCHITECTURE.md`: why the job and not the heartbeat decides. `CLAUDE.md` and `AGENTS.md`: the heartbeat only queues; the worker takes a list of schedules; a new kind of backup needs its number in `KEPT`; future dates.
- [ ] **Step 5: Run** `uv run pytest tests/unit -q`. Expected: all pass, `test_agents_file.py` too.
- [ ] **Step 6: Commit:** `docs: describe daily backups and their page` (the tests in a commit before it: `test(e2e): make and download a backup by keyboard`)

---

### Task 6: Before the pull request

- [ ] **Step 1: Run as CI does:** `uv run pytest --cov=tankobox --cov-fail-under=80`; mypy and ruff; `pnpm --dir web test --run`, `lint`, `typecheck`, `check:api`, `build`; `bash tests/e2e/test_container.sh`; `pnpm --dir web e2e`. Changed code has at least 80% coverage.
- [ ] **Step 2: One reviewer (Opus) on the whole branch,** with this plan and the design. Fixes go into the same pull request.
- [ ] **Step 3: Open the pull request,** with a picture of the page in light and dark and at 320 px. Its text says that issue 106 stays open.

## Not covered here

- Restoring: parts 3 and 4.
- A slow or hanging disk under `backups`. The job waits in the long lane, and only the log's silence shows it.
