# Change a library's folder: implementation plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** point a library at its folder's new place and keep every comic's progress, history and edits (issue 93).

**Architecture:** a check compares the new folder with the library's comics by path and size, and is kept in the database. The switch names that check, cancels the library's jobs, changes the folder and queues a scan, in one transaction. While the library is marked `just_moved`, the scanner gives no comic's record to other pages and asks about everything that is gone.

**Tech stack:** Python 3.14, FastAPI, SQLAlchemy, Alembic, SQLite; React, TanStack Query, Playwright. No new dependency.

**Spec:** `docs/superpowers/specs/2026-12-27-change-library-folder-design.md`

**Execution:** a fresh agent on Sonnet for each task, a reviewer on Opus after each, and a review of each pull request as a whole. **Not before issue 81 is merged,** as its migration comes first.

| Pull request to `develop` | Branch | Tasks | Title |
|---|---|---|---|
| 1 | `feature/just-moved-scan` | 1, 2 | `refactor(scan): keep records apart after a library has moved` |
| 2 | `feature/change-library-folder` | 3 to 6 | `feat(libraries): change a library's folder and keep your reading progress` |
| 3 | `feature/look-inside-files` | 7, 8 | `feat(libraries): find comics that were also renamed when a library's folder changes` |

The design and this plan are committed with pull request 1. Each branch starts from `develop` once the one before is merged.

## Global constraints

- Tests first. A `TODO.md` entry before task 1, and a `SUMMARY.md` entry before every commit. Conventional Commits, no co-author or AI lines.
- No library file is changed, apart from the write test that adding a library makes too.
- `application/` imports nothing from `infrastructure`. `domain/` imports only the standard library and itself.
- No file system call inside a write transaction.
- `PATCH /api/libraries/{id}` goes on refusing a path.
- Migrations take the next free numbers and import nothing from `tankobox`. `tables.py` matches them.
- Text for people is in `web/src/strings.ts`. After a change to the API: `pnpm --dir web gen:api`.
- `CLAUDE.md` and `AGENTS.md` change together.
- Invented names only. Never open `data/`.

## Review focus

- **A file that can't be read in the first scan after the switch:** its path must not lose the protection before it has been read (task 2).
- **A scan of the old folder that is still reading when the switch comes:** it writes nothing afterwards (task 4).
- **A small library, of nine comics or fewer, pointed at the wrong folder:** asked about, never marked (task 2).
- **The library changed between the check and the switch:** refused, with new numbers (task 4).
- **The new folder is inside the old one, or holds it:** allowed; only other libraries count (task 4).

---

## Pull request 1: the scanner's two rules

### Task 1: the mark, and asking about everything

**Files:**
- Create: `migrations/versions/NNNN_just_moved.py`
- Modify: `src/tankobox/infrastructure/tables.py`, `src/tankobox/domain/scan_plan.py`
- Test: `tests/unit/test_scan_plan.py`, `tests/integration/test_db.py`

**Interfaces:**
- Produces: `Library.just_moved: Mapped[bool]`, not null, server default `0`. `may_be_marked(total: int, gone: set[int], waiting: set[int], approved: set[int], *, only_confirmed: bool = False) -> set[int]`.

- [ ] **Test** in `test_scan_plan.py`:

```python
@pytest.mark.parametrize("count", [1, 9, 10])
def test_after_a_move_only_confirmed_comics_are_marked(count: int) -> None:
    gone = set(range(count))
    assert may_be_marked(500, gone, set(), set(), only_confirmed=True) == set()
    assert may_be_marked(500, gone, {0}, {0}, only_confirmed=True) == {0}
```

- [ ] **Test** in `test_db.py`, `test_libraries_from_before_have_not_just_moved`: upgrade to the revision before, insert a library, upgrade to the newest, `just_moved` is false.
- [ ] Run both, see them fail. `uv run pytest tests/unit/test_scan_plan.py tests/integration/test_db.py -v`
- [ ] Write the migration (`op.add_column`, in place) and the model. With `only_confirmed`, `may_be_marked` returns `gone & approved` and looks at nothing else.
- [ ] Run them, see them pass, `test_models_match_migrations` too. Commit: `refactor(scan): mark libraries that have just moved`.

### Task 2: no record goes to other pages after a move

**Files:**
- Modify: `src/tankobox/application/ports/scanning.py`, `src/tankobox/application/scanning.py` (`_finish`, `_apply_moves`), `src/tankobox/infrastructure/scan_repository.py`
- Test: `tests/integration/test_scanning.py`, `test_scan_repository.py`, `test_scan_fuzz.py`
- Documents: `CLAUDE.md`, `AGENTS.md`

**Interfaces:**
- Consumes: task 1.
- Produces: `ScannedLibrary.just_moved: bool`. `ScanRepository.record_scan(library_id: int, waiting: list[int], unread: Mapping[str, list[int]], *, settled: bool) -> None`, which clears `just_moved` if `settled`.

**Decisions**
- In `_apply_moves`, a held path with no mover whose own comic has a fingerprint: the comic is `displaced`, and what was read is stored with no id. A comic that was never read still takes the content — unless it has something of the user's, when it is displaced too, and `_sort` holds its read for the same reason (Rick, 2026-12-28, after review).
- `settled` is `not asked and not fresh`. `fresh` paths have been put off by `_defer`, and the next scan decides about them. While the mark is there it is also false while a file the scan could not read differs from the record at its path (Rick, 2026-12-28, after review): such a file has never been read, so the protection lasts until it has. It is also false while any known comic was left out of the listing (Rick, 2026-12-28, after review): a record whose file the listing could not show might take another's pages once it can be shown.
- A damaged or unreadable file at a known path is treated as today: the comic keeps everything.

- [ ] **Tests** in `test_scanning.py`. A helper `just_moved(env, root)` renames nothing: it sets `root_path`, `just_moved=True`, `unread_files={}` and points `env.root` at the new folder.
  - `test_after_a_move_another_comic_at_the_same_path_is_a_new_one`: `c001.cbz` of seed 1, at page 2. The new folder has `c001.cbz` of seed 9. After the scan the first record's id still has page 2 and seed 1's fingerprint; `c001.cbz` has a new id and no progress; `pending_missing` is 1.
  - `test_after_a_move_a_small_library_is_asked_about`: nine comics, a new folder with one other comic. `pending_missing` is 9, none is `MISSING`, `just_moved` stays.
  - `test_after_a_move_confirmed_comics_are_marked`: `approved_ids` holds the one that is gone. It is `MISSING`, `pending_missing` is 0, `just_moved` is false.
  - `test_the_protection_lasts_until_a_file_can_be_read`: as the first, but the new `c001.cbz` fails with `PermissionError` in the first scan (`fail_on`). `just_moved` stays; after a second, clean scan the first record still has seed 1's fingerprint and page 2.
  - `test_an_offline_scan_keeps_the_protection`: the new folder is empty. The library is offline and `just_moved` stays.
  - `test_a_moved_library_that_is_all_there_settles_at_once`: same files, opened by none if their times are the same (`spy_open`), every id and all progress kept, `just_moved` false.
  - `test_after_a_move_a_comic_found_elsewhere_keeps_its_progress`: seed 1 is at `sub/c001.cbz`, seed 9 at `c001.cbz`. The first record moves to `sub/c001.cbz`.
- [ ] Run them, see them fail. Without `just_moved`, `test_a_changed_file_with_no_match_keeps_its_id` must pass before and after.
- [ ] Write it. Run `uv run pytest tests/integration/test_scanning.py tests/integration/test_scan_repository.py`.
- [ ] **Random scans:** in `World.round`, with odds of 0.2 and before the faults, move `env.root` to a new name, set the library as `just_moved` does, and go on. Before each `settle`, approve what waits, as a deleted copy would keep the mark for good. The present checks must hold.
- [ ] `TANKOBOX_FUZZ_TRIALS=5000 uv run pytest tests/integration/test_scan_fuzz.py`. Expected: PASS.
- [ ] `CLAUDE.md` and `AGENTS.md`, "Files and scanning": "While `library.just_moved` is set, a path's record never takes other pages, and every comic that is gone and not confirmed is asked about, however few. A scan clears it once nothing waits and nothing is newly unreadable."
- [ ] All checks (below). Commit: `refactor(scan): keep records apart after a library has moved`. Pull request 1.

---

## Pull request 2: the quick check and the switch

### Task 3: comparing, and keeping the check

**Files:**
- Create: `src/tankobox/domain/folder_check.py`, `src/tankobox/application/ports/folder_change.py`, `src/tankobox/infrastructure/folder_change_repository.py`, `migrations/versions/NNNN_library_check.py`
- Modify: `tables.py`, `infrastructure/unit_of_work.py`
- Test: `tests/unit/test_folder_check.py`, `tests/integration/test_folder_change_repository.py`

**Interfaces — produces:**

```python
# domain/folder_check.py
@dataclass(frozen=True)
class Comparison[F: FoundFile]:
    total: int            # comics that are not missing
    missing: list[int]    # ids, sorted
    unmatched: list[F]    # files that are no known comic

def compare_folder[F: FoundFile](known: Sequence[KnownComic], found: Sequence[F]) -> Comparison[F]: ...
def digest(known: Iterable[KnownComic]) -> str: ...   # SHA-256 of id, path, size and status, by id

# application/ports/folder_change.py
@dataclass(frozen=True)
class NewCheck:
    library_id: int
    root_path: str
    total: int
    missing_ids: list[int]
    new_files: int
    digest: str

@dataclass(frozen=True)
class StoredCheck(NewCheck):
    id: int
    looked: bool
    job_id: int | None

class FolderChangeRepository(Protocol):
    def find(self, library_id: int) -> StoredCheck | None: ...
    def replace(self, check: NewCheck) -> StoredCheck: ...     # a new id, never used before
    def move(self, library_id: int, root_path: str, access: WriteAccess, confirmed: list[int]) -> None: ...

class FolderChangeRepositories(ScanRepositories, LibraryRepositories, Protocol):
    @property
    def folder_changes(self) -> FolderChangeRepository: ...
```

**Decisions**
- Table `library_check`: `id` (AUTOINCREMENT), `library_id` (unique, foreign key, `ON DELETE CASCADE`), and the fields above. `job_id` has no foreign key, as old jobs are pruned.
- `move` sets `root_path`, the write access, status online, `just_moved`, `waiting_ids = approved_ids = confirmed`, `pending_missing = 0`, `unread_files = {}`, and deletes the check.

- [ ] **Tests**, unit: same path and size is found, whatever the modified time; another size is missing, and its file is unmatched; a comic already missing counts in neither `total` nor `missing`, and its file is unmatched; no comics gives `total == 0`; `digest` ignores order and modified time, and changes with an added comic, a path, a size and a status.
- [ ] **Tests**, repository: `replace` twice leaves one row with a higher id; removing the library removes it; `move` sets each field named above.
- [ ] Run, see them fail, write, see them pass. Commit: `refactor(libraries): keep a check of a library's new folder`.

### Task 4: the check and the switch

**Files:**
- Create: `src/tankobox/application/folder_rules.py`, `src/tankobox/application/folder_change.py`
- Modify: `src/tankobox/application/libraries.py`
- Test: `tests/integration/test_folder_change.py`

**Interfaces — produces:**

```python
# folder_rules.py: moved out of LibraryService, which uses it, with no change of behaviour
class FolderRules:
    def __init__(self, folders: LibraryFolders) -> None: ...
    def usable(self, typed: str) -> str: ...     # was _checked_folder, then _subfolders
    def refuse_overlap(self, libraries: list[LocalLibrary], path: str) -> None: ...

# folder_change.py
class CheckOutdated(LibraryError): ...
class NothingFound(LibraryError): ...

@dataclass(frozen=True)
class FolderCheck:
    id: int
    path: str
    total: int
    found: int
    missing: int
    new_files: int
    usable: bool      # total == 0 or found > 0

class FolderChange:
    def __init__(self, uow: UnitOfWork[FolderChangeRepositories], queue: JobQueue,
                 folders: LibraryFolders, storages: Storages) -> None: ...
    def check(self, library_id: int, path: str) -> FolderCheck: ...
    def current(self, library_id: int) -> FolderCheck | None: ...
    def use(self, library_id: int, check_id: int) -> LibraryInfo: ...
```

**Decisions**
- Error classes stay importable from `application/libraries.py`. `FolderRules` may live beside them if that avoids a circular import.
- `check` lists with `find_comics` and turns `OSError` into `UnusableFolder`. The present folder is refused: "That is the library's folder already."
- `use`, before the transaction: the folder is still usable, and the write test. In it: the check has this id, `digest` of the comics now is the check's, `refuse_overlap` with every library but this one, `cancel_library_jobs`, `move`, `queue_scan`.
- `CheckOutdated`: "The library or the check has changed. Look at the new numbers." `NothingFound`: "None of this library's comics are in that folder."

- [ ] **Tests**, with `Env` from `test_scanning.py`, scanning after each switch and comparing ids, progress, history and edits:
  - `test_a_renamed_folder_keeps_everything`: check is 3 of 3, and after the scan `state()` is as before.
  - `test_a_copy_with_new_times_keeps_everything`.
  - `test_a_half_copied_folder_marks_only_what_was_shown`: 2 of 3 found. After the scan the third is `MISSING` with its progress, and `pending_missing` is 0.
  - `test_one_more_that_goes_after_the_check_is_asked_about`: a file is deleted between the switch and the scan. `pending_missing` is 1.
  - `test_a_folder_with_none_of_the_comics_is_refused`: `usable` is false, `use` raises `NothingFound`, and the library's row is as before.
  - `test_an_offline_library_can_be_moved` and `test_a_library_with_no_comics_can_be_moved`.
  - `test_a_scan_of_the_old_folder_writes_nothing_after_the_switch`: `use` is called from a spy on `open_comic` while the old scan reads. It ends with `JobStopped`, and no record of the old folder's new file exists.
  - `test_a_changed_library_makes_the_check_outdated` and `test_an_older_check_is_outdated`.
  - `test_the_new_folder_may_be_inside_the_old_one`, and `test_another_librarys_folder_is_refused`, also when that library is added after the check.
  - `test_going_back_restores_everything`.
- [ ] Run, see them fail. Do the move to `FolderRules` first, with `tests/unit/test_library_rules.py` and `test_libraries_api.py` unedited and passing, as a commit of its own: `refactor(libraries): share the rules for a library's folder`.
- [ ] Write it, see them pass. Commit: `feat(libraries): check a new folder and switch to it`.

### Task 5: the API

**Files:**
- Create: `src/tankobox/web/routes/folder_change.py`
- Modify: `src/tankobox/web/app.py`, `src/tankobox/web/routes/libraries.py` (`library_error`), `web/src/api-types.ts` (generated)
- Test: `tests/integration/test_folder_change_api.py`, `tests/integration/test_scale.py`

| Route | Body | Answer |
|---|---|---|
| `POST /api/libraries/{id}/folder-check` | `{path}` | 201 `FolderCheck` |
| `GET /api/libraries/{id}/folder-check` | | 200 `FolderCheck` or `null` |
| `PUT /api/libraries/{id}/folder` | `{check_id}` | 200 `Library` |

- [ ] **Tests:** each route's good answer; 401 without a login and 403 without the header; 404 for no such library; 409 for an outdated check, with `code` `check_outdated`, for nothing found, with `nothing_found`, and for an overlap; 422 for a path outside; `PATCH` with a path is still 422.
- [ ] **Test** in `test_scale.py`, `test_a_folder_check_of_20000_comics_is_quick`: 20,000 empty files made for it, compared with 20,000 records, in less than 2 seconds. Print the figure.
- [ ] Run, see them fail, write, see them pass. `pnpm --dir web gen:api`. Commit: `feat(api): check and change a library's folder`.

### Task 6: the window, and the documents

**Files:**
- Create: `web/src/components/ChangeFolderDialog.tsx`, `web/src/folder.test.tsx`, `tests/e2e/change-folder.spec.ts`
- Modify: `web/src/components/LibraryCard.tsx`, `web/src/queries.ts`, `web/src/strings.ts`
- Documents: `docs/user-guide.md`, `README.md`, `docs/superpowers/specs/2026-12-22-tankobox-design.md`, `TODO.md`, `SUMMARY.md`

**Decisions**
- `ChangeFolderDialog({library, onClose, onChanged})`: the `FolderPicker`, then the result. It opens at the picker.
- Edit gets a button "Change folder…". It closes Edit without saving. An offline card gets a button "Has its folder moved?".
- When the result comes, focus goes to its heading. "Use this folder" is not drawn if `usable` is false.
- On `check_outdated` the check is made again by itself, and its message stays above the new numbers.

**Texts** (`strings.changeFolder`): "Change folder of “{name}”"; "Now:"; "New:"; "Checking the folder…"; "{found} of {total} comics found here."; "{n} not found: they keep their progress and show as missing." ("1 not found: it keeps its progress and shows as missing."); "{n} files here are new and will be added." ("1 file here is new and will be added."); "None of this library’s comics were found here. Choose another folder."; "Use this folder"; "Choose another folder"; "Cancel".

- [ ] **Tests** in `folder.test.tsx`: from Edit and from an offline card; all found, some, none, one of each number; an outdated check; a folder that is refused shows the server's words; Cancel sends nothing; no axe violations in each state.
- [ ] **Browser test,** three engines, keyboard only: a library at `/libraries/a` is read to page 2, its folder is renamed to `b` and scanned, and the card is offline. A wrong folder with a comic of the same name is refused. `b` is used, the scan finishes, and the comic still says "Page 2".
- [ ] Run, see them fail, write, see them pass.
- [ ] User guide: "Keep a library folder's name" becomes "If a library's folder moves": change it in the app, what the numbers mean, that a copy may be read again, and still not to remove the library. README: take it off the roadmap's line. Main design: sections on libraries and offline protection.
- [ ] All checks, and `pnpm --dir web e2e change-folder accessibility`. Commit: `feat(web): change a library's folder`. Pull request 2, with pictures at 360 and 1280 px.

---

## Pull request 3: looking inside the files

### Task 7: the job

**Files:**
- Modify: `application/folder_change.py`, `application/ports/folder_change.py`, `infrastructure/folder_change_repository.py`, `worker/main.py`, `web/routes/folder_change.py`
- Test: `tests/integration/test_folder_change.py`, `test_folder_change_api.py`

**Interfaces — produces:**

```python
def look_inside(ctx: JobContext, payload: dict[str, Any], *,
                uow: UnitOfWork[FolderChangeRepositories],
                open_comic: OpenComic, storages: Storages) -> None: ...
# FolderChangeRepository
def start_looking(self, check_id: int, job_id: int) -> None: ...
def record_looked(self, check_id: int, result: NewCheck) -> bool: ...   # False if it was replaced
# FolderChange
def look(self, library_id: int, check_id: int) -> FolderCheck: ...
# FolderCheck gains
looking: Literal["no", "running", "done", "failed"]
looked_at: int
to_look_at: int
```

`POST /api/libraries/{id}/folder-check/look-inside` with `{check_id}` answers 202 with the `FolderCheck`.

**Decisions**
- Kind `look_inside`, lane `LONG`, payload `library_id` and `check_id`, dedupe key `look_inside:{check_id}`. A new check cancels the job of the one it replaces.
- It lists and compares again, then reads the `unmatched` files one at a time, for the fingerprint only: no cover, no metadata. It matches with `match_moves(new, left, {})`, where `left` is the comics not found that have a fingerprint.
- A file that can't be read as a comic is passed over. If the storage fails, the job reports it and records nothing, and `looking` is "failed".
- `looking` is "done" if the check was looked at, else goes by the job: unfinished is "running", ended or gone is "failed", none is "no".

- [ ] **Tests:** renamed and rearranged files are all found, and after the switch ids and progress are kept; two copies of one comic are not matched; a comic never read is not found; a wrong folder stays unusable with `looking` "done"; no cover is written and no library file changed; a damaged file does not stop it; a storage that goes away gives "failed"; a newer check makes the older job stop and write nothing; the switch cancels it; a restart of the worker runs it again.
- [ ] **Test:** the live updates and the library's card go on showing its scan, not this job.
- [ ] Run, see them fail, write, see them pass. Commit: `feat(libraries): match a moved library's comics by their pages`.

### Task 8: its button and progress

**Files:** `ChangeFolderDialog.tsx`, `queries.ts`, `strings.ts`, `folder.test.tsx`, `change-folder.spec.ts`, `docs/user-guide.md`, `TODO.md`, `SUMMARY.md`

**Decisions**
- "Look inside the files" is drawn when some comics are not found and `looking` is "no" or "failed".
- While "running", the check is asked for each second, and only while the window is open. The progress is in a `role="status"` that is announced at the start and the end, not for each file.
- The window opens at the result, not the picker, if the library's check is "running" or "done".

**Texts:** "Look inside the files"; "This can take a while. You can close this window: the result will be here."; "Looking inside {n} of {of} files…"; "The folder could not be read to the end. Try again."; after looking, with none found: "None of this library’s comics are in this folder, also by their pages. Choose another folder."

- [ ] **Tests:** the button in each state; closing and opening while it runs and after; none found after looking offers only another folder; no axe violations.
- [ ] **Browser test:** the folder is renamed and each file in it too. The quick check finds none, looking inside finds all, and "Page 2" is still there after the switch.
- [ ] Run, see them fail, write, see them pass. User guide: what the button is for. All checks. Commit: `feat(web): look inside the files of a library's new folder`. Pull request 3, which says "Closes #93".

---

## All checks

```bash
uv run pytest --cov=tankobox --cov-fail-under=80
uv run ruff check && uv run ruff format --check && uv run mypy --strict src tests/memory_uow.py
pnpm --dir web test --run && pnpm --dir web lint && pnpm --dir web typecheck && pnpm --dir web build
bash tests/e2e/test_container.sh
```

Container and browser tests need Docker, and run for one story at a time.

## `TODO.md` entry

```md
## [YYYY-MM-DD] Feature: Change a library's folder

**Objective:**
A library whose folder was renamed or moved keeps its reading progress (issue 93).

**Approach:**
As in `docs/superpowers/specs/2026-12-27-change-library-folder-design.md` and the plan of the same date, in three pull requests: the scanner's rules, the quick check and the switch, looking inside the files.

**Tests:**
Each way of moving a folder, a wrong folder with the same file names, small libraries, a scan of the old folder still running, random scans with moves, and a browser test with the keyboard only.

**Risks & Tradeoffs:**
A mistake in the scanner gives one comic's progress to another. The quick check has not been timed on a NAS.
```

## The issue's points, and the design's

| Asked for | Task |
|---|---|
| Choose the new folder, and see how many comics match before anything changes | 3 to 6 |
| Only some match, or none | 4, 6; by their pages in 7, 8 |
| Overlap, and a scan that is running | 4 |
| Progress after removing a library | Not here, as the design says |
| A wrong folder never loses progress, nor marks a library missing without asking | 1, 2, 4 |
