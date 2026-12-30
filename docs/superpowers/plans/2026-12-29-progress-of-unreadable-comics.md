# Progress of Unreadable Comics Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A comic that was renamed and can't be opened yet never loses its reading progress to the comic now at its old name, and one press joins comics that were kept apart by mistake.

**Architecture:** Each scan gets a number. The scanner notes in which scan a comic left its place and since when a file is unreadable. A plain function in `domain/scan_plan.py` says from that whether an unreadable file could be the comic. If so, the pages now at its name become a new comic that remembers the old one. `application/same_comics.py` joins such a pair, or stops asking about it.

**Tech Stack:** Python 3.14, SQLAlchemy, Alembic, SQLite, FastAPI, React with TanStack Query, vitest, Playwright. No new dependency.

**Spec:** `docs/superpowers/specs/2026-12-29-progress-of-unreadable-comics-design.md` (approved). "Case 1" to "case 10" below are those of its table. Read it first.

**Issue:** 96. Two pull requests to `develop`, released together:

| | Branch | Pull request title | Tasks |
|---|---|---|---|
| 1 | `bugfix/progress-of-unreadable-comics` | `fix(scan): keep your reading progress when a renamed comic can't be opened` | 1 to 6 |
| 2 | `feature/same-comics`, from the branch of 1, without waiting for its merge. Its pull request goes to that branch, and to `develop` once 1 is merged | `feat(library): give the new copy of a comic the reading progress of the old one` | 7 to 12 |

## Global Constraints

- Issues 106 and 98 are built at the same time, in worktrees of their own. Don't wait for them. Only the merges have an order: part 1 of issue 106 (backup before an upgrade), then this, then 98.
- `migrate_to` is in `tests/integration/test_db.py`. Part 1 of issue 106 moves it to `tests/old_database.py`. If `develop` has that by then, use it from there when you merge `develop` into this branch.
- The migration is `0016`, after `0015`. Check with `ls migrations/versions | tail -2`. If another has taken the number, use the next one everywhere below.
- With every file readable, nothing changes, except for a comic that was gone while its library was just moved.
- An unreadable file that was already there while the comic was still in its place changes nothing.
- No file in a library is written, and no file is read again because of the upgrade.
- Everything the scan learns is written in its last transaction, or not at all. No write transaction may come near 5 s.
- At most 500 pairs in one answer and in one request.
- UI text only in `web/src/strings.ts`, with ’ and “ ”. WCAG 2.1 AA: all by keyboard, focus never lost, results announced.
- After an API change: `pnpm --dir web gen:api`, and commit `web/src/api-types.ts`.
- `application/` imports nothing from `infrastructure` (`tests/unit/test_layers.py`).
- `CLAUDE.md` and `AGENTS.md` change together, with the same words.
- Every commit has its `SUMMARY.md` entry first; each pull request has its `TODO.md` entry before any code. No co-author or AI lines anywhere.
- No title or path from a real library in tests, logs, commits or pull requests.

## Review Focus

Not named by the design, and likely to bite. Each has a test in the task given.

1. **Thousands of files are unreadable at once,** say because `unar` is missing. The rule must not go through all of them for each comic while the lock is held (Task 1).
2. **A name that is not valid UTF-8 has to be stored.** It must come back from the database the same, and the scan must not fail on it (Task 2).
3. **Some pairs are left unticked when the answer is sent.** They must stay unticked in what is shown next, or a second press joins comics the person said are different (Task 9).
4. **The new copy was renamed, or the library's type was changed, before the button is pressed.** The pair still joins, at the new name, with fields read for the new type (Task 7).
5. **The same window is open in two tabs, or a scan starts while it is open.** The second answer changes nothing it should not, and the person is told (Tasks 8 and 9).

## Decisions made here

The design leaves these open.

- **The rule is asked with two values worked out once per scan:** the newest `since` of all unreadable files and left-out names, and the set of sizes of files that can't be opened.
- **While a library is marked just moved, every comic not in its place gets `LEFT_DURING_MOVE`,** also one that was missing before. Else a comic missing for a month could still give its record away after the move.
- **The new line is written only where an unreadable file could be the comic.** After a folder change alone, "may be in a file that can't be read" would be untrue. The card still offers those comics.
- **"Not in its place", for a pair, means that the old record is under a path no file can have** (`_no_file`: it begins with `/`). This also covers a comic that was never read but has something of the person's, kept apart after a folder change.
- **`kept_apart_id` is set only for a new comic,** not when a known comic was renamed over another. It has no foreign key, as that would rebuild the table. The last transaction of each scan clears it where the old record is gone or back in place, so a pair never returns by itself.
- **Which progress counts:** if the new copy is unread, that of the old. Otherwise the one read last. The same question, "is the new copy unread?", decides which rows are ticked at first.
- **The two buttons act on the ticked rows.** The window then shows what is left, and closes when nothing is.
- **Both pages of a pair have the buttons,** the new comic's and the missing one's. Joining from the new one's page leads to the old one's, as the new one is gone.
- **A name in the window is the old comic's.**

**Tried for this plan,** on a copy of the code outside the repository: the rule in this form, with 863 random trials with lasting faults and the usual ones, no failure; `test_scanning.py`, all passed once the test that puts back an older database also drops the new columns; the ten cases, the same results as in the design; the migration on a small database at `0015`; 10,000 replaced comics beside one bad file, longest write 1.2 s; 3,000 beside 3,000 bad files, 0.3 s; joining (id, progress, history, fields, search, a chain, a renamed copy, a changed type, the next scans), 500 pairs in 0.1 s; a left-out name that is not valid UTF-8, stored and read back; counting the pairs of 20,000 comics, 4 ms.

## Files

| File | For | PR |
|---|---|---|
| `src/tankobox/domain/scan_plan.py` | The rule and its named values | 1 |
| `migrations/versions/0016_kept_apart.py` (new), `infrastructure/tables.py` | Four new columns, and a new shape for one | 1 |
| `application/ports/scanning.py`, `infrastructure/scan_repository.py` | Reading and writing them | 1 |
| `infrastructure/folder_change_repository.py` | A folder change empties the left-out names | 1 |
| `application/scanning.py` | Asks the rule | 1 |
| `application/comic_fields.py` (new) | What a comic's fields become; moved out of `scanning.py` | 2 |
| `domain/browsing.py` | Which of two records of progress counts | 2 |
| `application/ports/same_comics.py`, `application/same_comics.py`, `infrastructure/same_comics_repository.py` (new) | Pairs, joining, "they are different" | 2 |
| `web/routes/same_comics.py` (new) | The two routes | 2 |
| `web/src/components/SameComicsDialog.tsx`, `web/src/sameComics.ts` (new) | The window, and the request it shares with the comic's page | 2 |

Paths without a start are under `src/tankobox/`.

---

# Pull request 1: the rule

### Task 1: The rule by itself

**Files:** Modify `src/tankobox/domain/scan_plan.py`. Test: `tests/unit/test_scan_plan.py`.

**Interfaces:** Produces:

```python
LEFT_UNKNOWN = 0        # nobody knows when it left: any unreadable file could be it
LEFT_DURING_MOVE = -1   # never gives its record away

@dataclass(frozen=True)
class UnreadFile:
    size: int
    mtime_ns: int
    since: int          # the scan in which it was first seen as it is

def could_be(left: int, size: int, newest: int | None, unopened: AbstractSet[int]) -> bool: ...
```

`newest` is the latest `since` of all unreadable files and left-out names, or `None` if there are none. `unopened` holds the sizes of the files that can't be opened (not of damaged ones).

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize(
    ("left", "newest", "expected"),
    [(5, 4, False), (5, 5, True), (5, 6, True), (5, None, False),
     (LEFT_UNKNOWN, 1, True), (LEFT_UNKNOWN, None, False)],
)
def test_a_file_unreadable_since_the_comic_left_could_be_it(
    left: int, newest: int | None, expected: bool
) -> None:
    assert could_be(left, 100, newest, set()) is expected

def test_a_file_that_cannot_be_opened_could_be_a_comic_of_its_size() -> None:
    assert could_be(5, 100, 4, {100})
    assert not could_be(5, 100, 4, {99, 101})

def test_the_rule_does_not_go_through_the_files() -> None:
    class Sizes(set[int]):
        def __iter__(self) -> Iterator[int]:
            raise AssertionError("one look for each comic, not one for each file")
    assert could_be(5, 100, 4, Sizes({100}))
```

- [ ] **Step 2: Run** `uv run pytest tests/unit/test_scan_plan.py -q`. Expected: FAIL, `could_be` can't be imported.
- [ ] **Step 3: Implement.** The docstring gives the design's sentence: "Other pages at a comic's name take its record only if no unreadable file could be that comic."
- [ ] **Step 4: Run it again,** with `uv run pytest tests/unit/test_layers.py -q`. Expected: pass.
- [ ] **Step 5: Commit:** `feat(scan): say when an unreadable file could be a comic`

---

### Task 2: What is remembered between scans

**Files:**
- Create: `migrations/versions/0016_kept_apart.py`
- Modify: `infrastructure/tables.py`, `application/ports/scanning.py`, `infrastructure/scan_repository.py`, `infrastructure/folder_change_repository.py`, `application/scanning.py` (only to fit)
- Test: `tests/integration/test_db.py`, `test_scan_repository.py`, `test_folder_change_repository.py`, `test_scanning.py`

**Interfaces:**
- Consumes: `UnreadFile`, `LEFT_UNKNOWN`.
- Produces, in the database. **Issue 106 part 3 (restore) must empty `library.left_out_names` and `library.unread_files`,** as `SqliteFolderChanges.move` does:

| Column | Type | Meaning |
|---|---|---|
| `library.scans` | integer, not null, default 0 | Scans that have finished |
| `library.left_out_names` | JSON object, not null, default `{}` | Name as the listing gave it → scan first left out |
| `library.unread_files` | as now | Path → `[size, mtime_ns, since]` |
| `comic.left_scan` | integer, null | `NULL` in its place, else the scan it left in, or a named value |
| `comic.kept_apart_id` | integer, null, no foreign key | For a new comic, the record it was kept apart from |

- Produces, in `application/ports/scanning.py`:

```python
# ScannedLibrary: unread_files: Mapping[str, UnreadFile]; new: left_out_names: Mapping[str, int]; scans: int
# KnownRecord: new, last: left_scan: int | None
# ScanRepository:
def keep_apart(self, library_id: int, records: Mapping[str, int]) -> None: ...  # path of a new comic -> old id
def record_scan(
    self, library_id: int, waiting: list[int], unread: Mapping[str, UnreadFile], *,
    left_out: Mapping[str, int], left: Mapping[int, int | None],
    settled: bool, kept: Sequence[int],
) -> None: ...
```

`left` holds only the comics whose `left_scan` changes. `record_scan` also adds 1 to `scans`, and clears each `kept_apart_id` of the library whose old record is gone or whose `disk_path` does not begin with `/`.

- [ ] **Step 1: Write the failing tests**

| Test | In | Asserts |
|---|---|---|
| `test_an_upgrade_knows_not_when_a_gone_comic_left` | `test_db.py`, with `migrate_to(engine, "0015")` | A library with `unread_files` `{"bad.cbz": [3, 4]}` and four comics: present, missing, damaged with a fingerprint, damaged without. After `upgrade`: `left_scan` is `NULL, 0, 0, NULL`; `kept_apart_id` all `NULL`; `unread_files` and `left_out_names` are `{}`; `scans` is 0 |
| `test_a_finished_scan_is_counted` | `test_scan_repository.py` | `scans` goes from 0 to 1 to 2 |
| `test_when_a_comic_left_is_kept` | same | `left={1: 5}` gives `left_scan` 5 from `known`; `left={1: None}` empties it; an id that is not there changes nothing and raises nothing |
| `test_unread_files_come_back_with_their_scan` | same | `{"y.cbz": UnreadFile(3, 4, 7)}` is given back equal |
| `test_a_left_out_name_that_is_no_text_comes_back` | same | `{"b\udcff.cbz": 3}` is given back equal in a new session |
| `test_a_new_comic_knows_whom_it_was_kept_apart_from` | same | `keep_apart(1, {"a.cbz": 9})` sets it on that path in that library only; it stays through `record_scan` while comic 9 has `disk_path` `/9/a.cbz`, and is empty once 9 is at `b.cbz`, or removed |
| `test_move_switches_the_library_and_spends_its_check` (there already) | `test_folder_change_repository.py` | Also `left_out_names == {}`, after a value was set |

- [ ] **Step 2: Fit the tests that hold the old shape:** `add_migration` and `test_a_failed_upgrade_changes_nothing` in `test_db.py` name `0015` as the newest: now `0016`. Search with `grep -rn '"0015"' tests` for more from issue 106, and change those that mean "the newest". In `test_scan_repository.py`: the inserted `unread_files`, and each `ScannedLibrary(`, `KnownRecord(` and `record_scan(`. `test_a_scan_writes_the_title_keys_that_the_upgrade_does` in `test_scanning.py` puts an older database back by hand: it must also drop the four new columns.
- [ ] **Step 3: Run** `uv run pytest tests/integration/test_db.py tests/integration/test_scan_repository.py tests/integration/test_folder_change_repository.py -q`. Expected: the new tests FAIL (no such column).
- [ ] **Step 4: Implement.**
  - The migration uses `op.add_column` with a `server_default` for the two that are not null, as `0014` does, and two `UPDATE`s.
  - `left` and `keep_apart` are each one statement with many parameter sets. Run it on `self._session.connection()`, after a `flush()`: `Session.execute` with a list would be SQLAlchemy's "bulk update by primary key", which fails on a comic removed meanwhile.
  - For now the scanner passes `left_out={}`, `left={}` and the number `library.scans + 1` as `since` of a new or changed file, keeping the old `since` of one with the same size and time. "Fresh" is then `since == number`. Its behaviour does not change.
- [ ] **Step 5: Run** those files with `test_scanning.py`, `test_scan_fuzz.py` and `test_folder_change.py`; then `uv run mypy --strict src tests/memory_uow.py` and `uv run ruff check && uv run ruff format --check`. Expected: all pass.
- [ ] **Step 6: Commit:** `feat(scan): remember when a comic left and since when a file is unreadable`

---

### Task 3: The scanner asks the rule

**Files:** Modify `application/scanning.py`. Test: `tests/integration/test_scanning.py`.

**Interfaces:**
- Consumes: Tasks 1 and 2.
- Produces: `comic.left_scan` and `comic.kept_apart_id` filled in for pull request 2. `is_parked` stays.

- [ ] **Step 1: Write the failing tests.** Use the helpers there: `book`, `content`, `fail_on`, `just_moved`, `env.read`, `env.scan`. A file "can't be opened" when `archives.open_comic` raises `PermissionError(errno.EACCES, "Permission denied")` for it, and is "half copied" when only its first 120 bytes are there. In each test the comics that matter have progress. At the end every file is made whole and two scans run.

| Test | Given | Asserts |
|---|---|---|
| `test_another_comic_at_the_old_name_never_takes_the_progress` | Cases 1, 2, 3, 4, 5 and 7, each with both faults (case 5: b can't be opened), lasting 1, 2, 3 and 5 scans | While it lasts, from the second scan: the new pages are at `a.cbz` under a new id, with no progress. At the end each old comic has its id, fingerprint and progress, at the name its pages have now |
| `test_a_copy_that_cannot_be_opened_is_told_by_its_size` | Case 6 | The same |
| `test_a_comic_that_left_during_a_folder_change_never_gives_its_record_away` | Case 8, both ways: the half-copied file completes after 2 scans; the comic is confirmed as missing, and then another is put there. Also: the comic was missing before the move | The old record keeps its fingerprint and progress |
| `test_a_comic_with_a_missing_twin_is_asked_about_not_marked` | Case 9, with both faults | After 2 scans the comic is not missing, `waiting_ids == [its id]` and `pending_missing == 1`. When c opens it is at c, with its progress. A half-copied comic with a missing twin is asked about too |
| `test_a_name_that_cannot_be_listed_may_be_the_comic` | Case 10: `LocalStorage.walk` leaves `b.cbz` out and reports `scanning.Skipped("b\udcff.cbz", …)`, as in `test_a_known_comic_the_walk_cannot_list_is_not_missing` | As the first test. On the first scan a is put off |
| `test_a_name_left_out_never_makes_a_healthy_comic_look_lost` | The left-out name, read as NFC, is that of a healthy comic, there for 3 scans. Then a better copy of the comic. Also with `just_moved` | The better copy keeps id and progress. After `just_moved`, the mark is gone after 2 scans |
| `test_the_new_line_is_written_after_the_last_transaction` | Case 1, second scan | `env.queue.failures(job.id)` has `a.cbz` with exactly `_KEPT_APART`. Its write begins after the commit of the transaction that moved the record. A third scan has no such line |
| `test_no_line_blames_a_file_when_the_folder_changed` | `just_moved`, another comic at a, nothing unreadable | a is kept apart (`kept_apart_id` set), and there is no line for it |
| `test_a_batch_beside_one_bad_file_is_kept_apart` | 12 comics replaced, and `bad.cbz` new; 2 scans | 12 new comics, each with the `kept_apart_id` of the old one; none of the 12 progresses moved |
| `test_a_damaged_comic_beside_another_is_kept_apart_when_replaced` | Two comics damaged in one scan, then one replaced by another edition | The new edition is a new comic; the old record keeps its progress |
| `test_a_replaced_comic_keeps_its_progress_beside_an_old_bad_file` | `bad.cbz` for 3 scans, then a replaced; also with no bad file | The same id and progress, no `kept_apart_id`. This passes before the change too |
| `test_a_comic_found_again_is_kept_apart_from_nobody` | Case 1, then b opens | No comic has a `kept_apart_id`; the old one's `left_scan` is `None` |
| `test_a_comic_removed_during_the_scan_is_passed_over` | Case 1; the old comic's row is deleted when `b.cbz` is opened in the second scan | The scan finishes; the pages at a are a comic |

- [ ] **Step 2: Run** `uv run pytest tests/integration/test_scanning.py -q`. Expected: the new tests FAIL, except the one that says otherwise.

- [ ] **Step 3: Implement.** What the tests leave open:
  - `_run` loads `scans + 1` as this scan's number, and fills the left-out names from `skipped`, by `item.path` as it is, keeping an earlier number. They never go into `unread`. A name first left out in this scan counts as newly unreadable: for `_defer`, for who is asked about, and for settling.
  - Work out `newest` and `unopened` once, after `_sort`. `unopened` takes the size of each `Failed` result.
  - "When it left", for the rule: `left_scan`; if that is `None`, this scan's number for a `PRESENT` comic, else `LEFT_UNKNOWN`.
  - **A record at a name with other pages is kept apart** if it has a fingerprint and the library is just moved, or its `left_scan` is `LEFT_DURING_MOVE`, or a file could be it. With no fingerprint: only while just moved, and only if it is in `userful`, as now. `_apply_moves` and the guess in `_prepare` ask the same function.
  - `_apply_moves` counts a damaged comic among those gone before only if no file could be it.
  - `_still_wanted` also needs that a file could be the comic. Such a comic, if gone and not approved, is never marked. It is in `waiting_ids` once nothing unreadable is new.
  - `left_scan`, worked out for each considered comic with a fingerprint, in the last transaction:

| The comic | `left_scan` |
|---|---|
| Moved to its pages, or in the listing with nothing against it | `None` |
| Not in the listing, put off, or kept apart or pushed off its path in this scan | Left |
| Its file is unreadable, and has the size and time on record | As it was |
| Its file is unreadable, and differs | Left |

  - "Left" is `LEFT_DURING_MOVE` while just moved, also over an earlier value; else the earlier value; else when it left, as above.
  - `keep_apart` runs after `_store`, for the new comics only.
  - After `_finish`, for each new comic whose old record a file could be: `raise_if_cancelled()`, then `item_failed` with `_KEPT_APART`: "Another comic was here before, and may be in a file that can't be read. It keeps its reading progress and shows as missing until it is found."

- [ ] **Step 4: Run** `test_scanning.py`, `test_scan_repository.py`, `test_folder_change.py` and `test_folder_change_api.py`, then mypy and ruff. Expected: all pass.
- [ ] **Step 5: Commit:** `fix(scan): keep a comic's record while an unreadable file could be it`

---

### Task 4: Random scans and the write lock

**Files:** Modify `tests/integration/test_scan_fuzz.py`, `tests/integration/test_scanning.py`.

- [ ] **Step 1: Let faults last.** Remove `may_stay_faulty` and what only it used. Any fault lasts 2 or 3 scans. `reset` also empties `left_out_names` and sets `scans` to 0. The docstring no longer says that a fault lasts one scan.
- [ ] **Step 2: Check that this finds the bug.** For a moment, let the function of Task 3 that keeps records apart answer as before (only while just moved), and run `TANKOBOX_FUZZ_TRIALS=200 uv run pytest tests/integration/test_scan_fuzz.py -q`. Expected: FAIL. Put it back and run it again. Expected: pass.
- [ ] **Step 3: The lock.** `test_the_lock_is_not_held_longer_for_each_comic_moved` gets the case `"a bad file"`: the same changed files as `"the mark"`, but instead of `just_moved`, `bad{count}.cbz` is written and one scan runs before the measured one. It has the limits of `"the mark"`: `len(few) + 2 * 60` statements, 4 for the index, 63 comics found by "new".
- [ ] **Step 4: Run both files.** Expected: pass. Then `TANKOBOX_FUZZ_TRIALS=5000 uv run pytest tests/integration/test_scan_fuzz.py -q` in the background, about 15 minutes. Expected: pass. A failure names its trial: put it right in the scanner, not in the test.
- [ ] **Step 5: Commit:** `test(scan): let faults last in the random scans`

---

### Task 5: The documents

**Files:** Modify `CLAUDE.md`, `AGENTS.md`, `ARCHITECTURE.md`, `docs/superpowers/specs/2026-12-22-tankobox-design.md`, `docs/user-guide.md`.

- [ ] **Step 1: `CLAUDE.md` and `AGENTS.md`,** under "Files and scanning": the rule in the design's words; `could_be` holds it; what `left_scan`, `LEFT_UNKNOWN`, `LEFT_DURING_MOVE`, `unread_files`, `left_out_names` and `kept_apart_id` mean, and that whatever marks a library as just moved empties the two lists. A left-out name never goes into `unread_files`. Lines for the scan's list are written after the last transaction. Correct the present lines on `library.unread_files` and on comics whose path has other pages.
- [ ] **Step 2: `ARCHITECTURE.md`,** "Following moved files": the last lines but one, on a changed file at the same path, get the new exception and its reason. Say too that a file Tankobox never could open has no fingerprint, so a "read" mark on it goes to whatever is put at its name.
- [ ] **Step 3: The main design,** section 7.2: one point with the rule and a link to this design. **The user guide,** "Scanning", in plain words: what happens when a renamed comic can't be opened, that it shows under **Missing comics** with its progress until its file opens, and that meanwhile a better copy put at a comic's name can start unread.
- [ ] **Step 4: Run** `uv run pytest tests/unit -q`. Expected: pass, `test_agents_file.py` too.
- [ ] **Step 5: Commit:** `docs: say how a comic that can't be opened keeps its progress`

---

### Task 6: Before pull request 1

- [ ] **Step 1: Measure the write lock in the container,** on this branch and on `develop`. Build each image (`docker build -t NAME .`). A throwaway script in the scratchpad, mounted read-only and run with `--entrypoint python`, does what `Env` in `test_scanning.py` does (that file can't be used, as pytest is not in the image): 20,000 CBZs with one small invented page each, scan; replace all with others and add one `bad.cbz`, scan; then scan again and time each write transaction from `BEGIN IMMEDIATE` to its commit, with the listeners `statements_holding_the_lock` uses. On `develop` the third scan is the one that stores the replaced comics, too. Run each three times in turn, and compare the middle values of the longest write. More than a tenth slower must be put right before merging. Write both numbers in the pull request. Remove only these images and containers.
- [ ] **Step 2: Run as CI does:** `uv run pytest --cov=tankobox --cov-fail-under=80`, mypy, ruff, `bash tests/e2e/test_container.sh`, `pnpm --dir web e2e --grep-invert @scale`. New code has at least 80% coverage.
- [ ] **Step 3: One reviewer (Opus) on the whole branch,** with this plan and the design. Fixes go into the same pull request, and the 5,000 trials run again if the scanner changed.
- [ ] **Step 4: Open the pull request.** It says that issue 96 stays open, and that it should not be released before the second one.

---

# Pull request 2: These are the same comics

### Task 7: Joining

**Files:**
- Create: `application/comic_fields.py`, `application/ports/same_comics.py`, `application/same_comics.py`, `infrastructure/same_comics_repository.py`
- Modify: `application/scanning.py`, `domain/browsing.py`, `application/libraries.py`, `application/catalog.py`, `application/ports/catalog.py`, `infrastructure/catalog_repository.py`, `infrastructure/unit_of_work.py`
- Test: `tests/unit/test_browsing.py`, `tests/integration/test_same_comics.py`, `tests/integration/test_catalog_repository.py`

**Interfaces:**
- Consumes: `kept_apart_id`, `left_scan`; `ScanRepository.comics`, `replace_content`, `describe`; `JobRepository.latest_scans`.
- Produces:

```python
# application/comic_fields.py, moved from scanning.py, which imports them; behaviour unchanged
def merged_fields(...)      # was _merged
def field_values(...)       # was _values
def describe(...)           # was _describe

# domain/browsing.py
def joined_progress(old: ProgressRecord | None, new: ProgressRecord | None) -> ProgressRecord | None: ...

# application/ports/same_comics.py
@dataclass(frozen=True)
class Pair:
    old_id: int
    new_id: int

class SameComicsRepository(Protocol):
    def count(self, library_id: int) -> int: ...
    def pairs(self, library_id: int, limit: int) -> list[Pair]: ...     # by the old title, then the new id
    def still_apart(self, library_id: int, pairs: Sequence[Pair]) -> list[Pair]: ...
    def pair_of(self, comic_id: int) -> Pair | None: ...                # as either of the two
    def contents(self, comic_ids: Sequence[int]) -> dict[int, FileContent]: ...
    def forget(self, pairs: Sequence[Pair]) -> None: ...                # empties kept_apart_id
    def take_over(self, library_id: int, pairs: Sequence[Pair], rule: JoinRule) -> None: ...

JoinRule = Callable[[ProgressRecord | None, ProgressRecord | None], ProgressRecord | None]

class SameComicsRepositories(ScanRepositories, LibraryRepositories, CatalogRepositories, Protocol):
    @property
    def same_comics(self) -> SameComicsRepository: ...

# application/same_comics.py
AT_ONCE = 500

@dataclass(frozen=True)
class PairShown:
    old: Item
    new: Item

@dataclass(frozen=True)
class PairList:
    total: int
    pairs: list[PairShown]

@dataclass(frozen=True)
class Answered:
    changed: int
    no_longer: int

class SameComics:
    def __init__(self, uow: UnitOfWork[SameComicsRepositories]) -> None: ...
    def kept_apart(self, library_id: int) -> PairList: ...                             # LibraryNotFound
    def same(self, library_id: int, pairs: Sequence[Pair]) -> Answered: ...            # and ScanRunning
    def different(self, library_id: int, pairs: Sequence[Pair]) -> Answered: ...       # and ScanRunning

# application/libraries.py
class ScanRunning(LibraryError): ...   # "A scan of this library is running. Try again when it has ended."

# application/ports/catalog.py, CatalogRepository; the columns of `matching`, shared with it
def listed(self, comic_ids: Sequence[int], field_names: Collection[str]) -> dict[int, ListedComic]: ...
```

`catalog._item` and `_LISTED_FIELDS` lose their underscore. **A pair** is a `PRESENT` comic of the library whose `kept_apart_id` names a comic whose `disk_path` begins with `/`.

- [ ] **Step 1: Write the failing unit tests** of `joined_progress`: none and none; only old; only new; new is there but unread (page 0, not finished, newer): old; new in progress and read later: new; new in progress and read earlier: old; old unread and new in progress, whatever the times: new. The record comes back whole, with `reader` and `sequence`.

- [ ] **Step 2: Write the failing tests of joining.** A fixture makes a real pair: `Env` from `test_scanning.py`, a comic at a with `ComicInfo` series "Oldname", replaced by another with series "Newname" beside a new `bad.cbz`, two scans.

| Test | Asserts |
|---|---|
| `test_the_old_record_takes_the_new_file` | One comic at `a.cbz`: the old id, `added_at` and progress; the new fingerprint, size and page count; `PRESENT`; `left_scan` and its `kept_apart_id` `None`. The new id is gone. `Answered(1, 0)` |
| `test_fields_are_those_of_a_replaced_comic` | A user's edit stays; `Series` from the new file wins over that of the old file; a field only the old file had stays. Compared with `env.fields` after the same replacement with no bad file: equal |
| `test_it_is_found_by_its_new_words` | Searching "newname" gives the old id, "oldname" nothing; `title_sort` is that of the new name |
| `test_a_copy_read_meanwhile_keeps_both_histories` | One `ComicRead` with the same `reading` on both, one mark on the new: the old has each once. The place read last is kept |
| `test_it_leaves_the_comics_waiting` | The old id was in `waiting_ids` and `approved_ids`: gone from both, and `pending_missing` is the length of what is left |
| `test_the_next_scans_leave_it_alone` | Two more scans: the same ids, no new comic, no failure for it. Replaced once more beside the same bad file, it keeps its id |
| `test_a_pair_joins_after_a_rename_and_a_change_of_type` | The new copy was renamed to `later.cbz` and scanned; then the library's type was changed to manga: joined at `later.cbz`, `filename_type` is manga |
| `test_kept_apart_twice_is_put_right_one_by_one` | a replaced, and replaced again, each beside a newly bad file: the pair is (second, third); joined, it is (first, second); joined, one comic with the first id |
| `test_what_no_longer_applies_changes_nothing` | A pair joined already, one whose old comic was found, one whose old was removed, one of another library, ids that never were, and one good pair: `Answered(1, 5)`, and the rest is as before |
| `test_the_same_pair_twice_in_one_request_counts_once` | `Answered(1, 1)` |
| `test_different_stops_asking` | `kept_apart_id` is `None`; both comics are otherwise as before; the count is 0, also after a scan |
| `test_nothing_while_a_scan_runs` | A scan of this library is claimed: `ScanRunning` from both, nothing changed. Queued only, or of another library: it works |
| `test_a_failure_changes_nothing` | `search_index.write` raises: both comics are as before |
| `test_500_at_once` | 501 pairs: `kept_apart` gives 500 and a total of 501; `same` with 500 takes one write transaction and changes 500 |
| `test_no_such_library` | `LibraryNotFound` from all three |

  In `test_catalog_repository.py`: `listed` gives the same `ListedComic` as `matching` does, and leaves out ids that are not there.

- [ ] **Step 3: Run them.** Expected: FAIL, no module `tankobox.application.same_comics`.
- [ ] **Step 4: Move the three helpers** and run `test_scanning.py`. Expected: pass, with nothing else changed.
- [ ] **Step 5: Implement.** Look for the running scan and check the pairs inside the write transaction that changes them. The order in `same`:
  1. `scans.comics` of both ids of each pair, and `contents` of the new ones.
  2. `take_over`: progress by the rule; history with `update(ComicRead)…prefix_with("OR IGNORE")`, as a reading counts once for each comic; flush; delete the new comics with one `DELETE`, which takes the rest of theirs along; `left_scan` of the old; the waiting lists. The new record must be gone **before** the old one takes its path, as a path is unique in a library and SQLAlchemy sends updates before deletes.
  3. For each pair `replace_content`, then `describe` with `renamed=True` and, as what the file says, the new record's fields whose source is `Source.FILE`.
  4. `search_index.write` for all at once.
- [ ] **Step 6: Run** the three test files, `test_scanning.py`, `test_layers.py`, mypy and ruff. Expected: all pass.
- [ ] **Step 7: Commit:** `feat(library): join a comic with its new copy`

---

### Task 8: The routes

**Files:**
- Create: `web/routes/same_comics.py`
- Modify: `web/app.py`, `web/routes/libraries.py`, `web/routes/comics.py`, `application/catalog.py`, `application/ports/libraries.py`, `application/ports/catalog.py`, `infrastructure/library_repository.py`, `tests/memory_uow.py`, `web/src/api-types.ts` (generated), `web/src/test/server.ts`
- Test: `tests/integration/test_same_comics_api.py`, `test_libraries_contract.py`, `test_catalog_api.py`

**Interfaces:**
- Consumes: `SameComics`, `Pair`, `ScanRunning`.
- Produces: `GET` and `POST /api/libraries/{library_id}/kept-apart`, with

```python
class PairIds(BaseModel):            # extra="forbid"; both ids 1 to 2**63 - 1
    old_id: int
    new_id: int
class KeptApartPair(FromAttributes):
    old: ComicItem
    new: ComicItem
class KeptApart(FromAttributes):
    total: int
    pairs: list[KeptApartPair]
class SameComicsAnswer(BaseModel):   # extra="forbid"
    answer: Literal["same", "different"]
    pairs: list[PairIds]             # 1 to 500
class SameComicsResult(FromAttributes):
    changed: int
    no_longer: int
```

  `Library` (and `LibraryInfo`, last) gets `kept_apart: int`. `ComicDetail` (and `Detail`) gets `kept_apart: PairIds | None`, from `pair_of` in the same read as `find`. `PairIds` is in `web/routes/comics.py`, so that neither route file imports the other in a circle.

- [ ] **Step 1: Write the failing tests,** with the fixtures of `test_folder_change_api.py`, and pairs made by setting `kept_apart_id` and the old one's `disk_path` in the database:
  - `GET` gives the total and both comics of each pair, the old one with its progress. An empty list for a library with none. 404 for no such library.
  - `POST` `same` and `different`: 200 with both counts. The same body again: `changed` 0, `no_longer` 1.
  - 409 with code `scan_running` while a scan of that library runs. 422 for no pairs, 501 pairs, another word than the two, and an extra key. 401 when signed out, 403 without `X-Tankobox`.
  - A body of 500 pairs with ids of 12 digits is accepted (below 64 KiB).
  - `GET /api/libraries` counts the pairs, and 0 once they are answered. `test_libraries_contract.py`: 0 for a new library, in both kinds.
  - `GET /api/comics/{id}` names the pair for the old and for the new comic, and is `null` for any other.
- [ ] **Step 2: Run them.** Expected: FAIL (404, and no `kept_apart`).
- [ ] **Step 3: Implement,** in the shape of `web/routes/folder_change.py`: the service in `app.state.same_comics`, the router in the loop of `create_app`, `ScanRunning` in `_CODES` and in the statuses of `library_error`. The count is a correlated subquery in `_infos`, not a second join, which would multiply the comics counted. The list of libraries is asked for every second while a page is open.
- [ ] **Step 4: Run** `pnpm --dir web gen:api`, and add `kept_apart: 0` to `library()` and `kept_apart: null` to `detail()` in `web/src/test/server.ts`.
- [ ] **Step 5: Run** the three test files, `uv run pytest tests/unit -q`, mypy, ruff and `pnpm --dir web typecheck`. Expected: all pass.
- [ ] **Step 6: Commit:** `feat(api): list comics kept apart, and take the answer about them`

---

### Task 9: The card and the window

**Files:**
- Create: `web/src/components/SameComicsDialog.tsx`, `web/src/sameComics.ts`, `web/src/sameComics.test.tsx`
- Modify: `web/src/components/LibraryCard.tsx`, `web/src/queries.ts`, `web/src/strings.ts`, `web/src/styles.css`

**Interfaces:**
- Consumes: the routes of Task 8; `Dialog` (with `atTitle`), `names`, `errorText`.
- Produces: `keptApartQuery(libraryId: number)` in `queries.ts`, with the key `['kept-apart', libraryId]`; in `sameComics.ts`:

```ts
/** Sends the answer, then has the libraries, the lists, both comics and the pairs read again. */
export function useSameComics(libraryId: number): UseMutationResult<
  Schemas['SameComicsResult'], Error, { answer: 'same' | 'different'; pairs: Schemas['PairIds'][] }>
```

  and `SameComicsDialog({ library, onClose, onDone })`, where `onDone` is called when nothing is left.

- [ ] **Step 1: The words,** in `strings.ts`, `sameComics`:

| Key | Words |
|---|---|
| `card(n)` | "12 comics may be new copies of ones that are gone." / "1 comic may be a new copy of one that is gone." |
| `look` | "Look at them…" |
| `title` | "Are these the same comics?" |
| `why` | "Another file took the place of each of these, and Tankobox could not tell if it is the same comic." |
| `untick` | "Untick any that you renamed or moved." |
| `noUndo` | "This can’t be undone. If a file that can’t be read turns out to be the old comic, it is then a new, unread one." |
| `wasRead`, `wasOnPage(page, pages)`, `notRead` | "was read" / "was on page 40 of 180", or "was on page 40" if the count is not known / "not read" |
| `copyRead` | "The new copy has been read." |
| `more(shown, total)` | "The first 500 of 1,234 are shown." |
| `same`, `different`, `close` | "These are the same comics" / "They are different" / "Close" |
| `joined(n)`, `parted(n)` | "12 comics have their progress again." / "Tankobox won’t ask about these 3 again.", and both for 1 |
| `noLonger(n)` | "2 had changed meanwhile, so nothing was done with them.", and for 1 |

  In `errors.codes`: `scan_running`: "A scan of this library is running. Try again when it has ended."

- [ ] **Step 2: Write the failing tests** in `sameComics.test.tsx`, with `Server` and `renderApp`:
  - With `kept_apart: 0` there is no such line. With 12 there is, before the question about comics no longer in their folders when both are there.
  - The button opens the window, with the focus on its title. Each row is a checkbox named by the old comic's name and its progress, for manga by volume and chapter. All are ticked, except those whose new copy has a status other than `unread`; these say so.
  - **These are the same comics** sends exactly the ticked pairs, once, also when pressed twice quickly. With nothing ticked, both buttons are `aria-disabled` and send nothing.
  - One of three is unticked, and `same` is sent: the window then shows that one, still unticked, and a `role="status"` says "2 comics have their progress again." The focus is on the title.
  - When nothing is left, the window closes and the focus is on the card's title.
  - 501 pairs: "The first 500 of 501 are shown.", and after the answer the last one, ticked.
  - `no_longer: 1` is said. 409 `scan_running` is said with `role="alert"`, and the ticks stay.
  - Escape and **Close** change nothing.
  - `expectNoViolations` with the window open.
- [ ] **Step 3: Run** `pnpm --dir web test --run sameComics`. Expected: FAIL.
- [ ] **Step 4: Implement.** Keep what the person ticked or unticked by the new comic's id for as long as the window is open; a row without such a choice has its first state. The rows are in a `fieldset` whose `legend` is the `untick` line, and which scrolls by itself at half the window's height, so that the buttons stay in reach. Use `.choice-row`. A long name breaks rather than being cut. In `LibraryCard`, `dialog` gets the value `'same'`, and the line uses `obi` and `answer` as the others do.
- [ ] **Step 5: Run** `pnpm --dir web test --run`, `lint` and `typecheck`. Expected: all pass.
- [ ] **Step 6: Commit:** `feat(web): ask on a library's card which comics are the same`

---

### Task 10: The page of one comic

**Files:** Modify `web/src/routes/comic.tsx`, `web/src/strings.ts`, `web/src/comic.test.tsx`.

**Interfaces:** Consumes `ComicDetail.kept_apart` and `useSameComics`.

- [ ] **Step 1: Write the failing tests:**
  - With `kept_apart: null` there is neither button.
  - On the new comic's page: "This file took the place of another comic, and Tankobox could not tell if it is the same one." with both buttons and `noUndo`. On the old one's (its `id` is `old_id`): "Another file took this comic’s place, and Tankobox could not tell if it is the same comic."
  - **These are the same comics** sends this one pair. From the new page the address becomes `/comics/{old_id}`, in place of the old entry, and that comic is shown. From the old page it stays, now with a **Read** button.
  - **They are different**: the block goes, and the focus is on the page's heading.
  - `changed: 0`: the comic is read again and `noLonger(1)` is said. 409: `role="alert"`.
  - `expectNoViolations`.
- [ ] **Step 2: Run** `pnpm --dir web test --run comic.test`. Expected: FAIL.
- [ ] **Step 3: Implement** between the notices and the cover, as an `obi padded` block. Remove the new comic's cached answer only after leaving its page, as `remove` does there.
- [ ] **Step 4: Run** all web tests, lint and typecheck. Expected: pass.
- [ ] **Step 5: Commit:** `feat(web): ask on a comic's page if it is the same comic`

---

### Task 11: In a browser, and the documents

**Files:** Create `tests/e2e/same-comics.spec.ts`. Modify `docs/user-guide.md`, `ARCHITECTURE.md`, `CLAUDE.md`, `AGENTS.md`.

- [ ] **Step 1: Write the browser test,** by keyboard only, in the manner of `change-folder.spec.ts`: start with the set `shelf`, read `Invented Comic 001` to page 3, and wait for the place to be saved. On disk, copy `Invented Comic 002.cbz` over `001`, and write `bad.cbz` with a few bytes. Press **Scan now** twice, each time waiting for the end. The card says "1 comic may be a new copy of one that is gone." Open the window: no serious axe violation, checked as in `accessibility.spec.ts`. Press **These are the same comics**: the line is gone, and the comic at its old address says "Page 3 of 4". Also look at the window at 320 × 568 with a long name: nothing sticks out, and the buttons can be reached.
- [ ] **Step 2: Run** `pnpm --dir web e2e same-comics`. Expected: pass in all three browsers.
- [ ] **Step 3: The documents.** The guide, "Scanning": when the line comes, what each button does, that it can't be undone, and that the ticks matter if some were renamed. `ARCHITECTURE.md`: a joined comic keeps the old record. `CLAUDE.md` and `AGENTS.md`: what a pair is, that only `same_comics.py` joins, never while a scan of that library runs, and that the new record goes before the old takes its path. For the later work on editing metadata: joining does not yet carry over what a person edited on the new copy, as nothing can be edited today.
- [ ] **Step 4: Run** `uv run pytest tests/unit -q`. Expected: pass.
- [ ] **Step 5: Commit:** `docs: say how to join a comic with its new copy`

---

### Task 12: Before pull request 2

- [ ] **Step 1: Run as CI does:** `uv run pytest --cov=tankobox --cov-fail-under=80`; mypy; ruff; in `web/`: `test --run`, `lint`, `typecheck`, `check:api`, `build`; `bash tests/e2e/test_container.sh`; `pnpm --dir web e2e`. New code has at least 80% coverage.
- [ ] **Step 2: Once by hand, in a new folder in the scratchpad, never with `data/`:** start the published `0.2.0` with invented comics, one missing, one damaged and one read. Change to the new image: the upgrade runs, and, if part 1 of issue 106 is in `develop`, a backup of the old database is there. Rename the read comic, take its permissions away (`chmod 000`), and put another at its name. If Docker still reads it, cut the file to its first 120 bytes instead, and put the whole one back later. After two scans it is missing with its progress; once it can be read again and a scan has run, it is at its new name with it. Write what was seen in the pull request. Remove only these containers and folders.
- [ ] **Step 3: One reviewer (Opus) on the whole branch,** with this plan and the design. Fixes go into the same pull request.
- [ ] **Step 4: Open the pull request.** Once it is merged: link and close issue 96, and check that it is Done on the project.

## Not covered here

- A network share, and a slow NAS under the write lock. The container on this machine is the nearest there is.
- Taking a join back.
- A reader open on the new copy while it is joined: its next page turn is not saved, as the design accepts.
- Emptying `left_out_names` on a restore: part 3 of issue 106.
