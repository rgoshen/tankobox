# Read PNG Pages in Full Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Two comics that differ in one PNG page are no longer taken for each other, and comics already scanned get there without losing progress.

**Architecture:** What a comic's pages are known by becomes one value, `Identity`: today's fingerprint, and a full one if there are PNG pages. `domain/scan_plan.py` compares by it. The scanner stores both, and a new last part of each scan works them out for comics that have only the old one. Pages, covers and saves accept both.

**Tech Stack:** Python 3.14 (`hashlib`, `zlib`), SQLAlchemy, Alembic, FastAPI, pytest, React with TanStack Query, vitest, Playwright. No new dependency, and no library call that the code doesn't use already.

**Spec:** `docs/superpowers/specs/2026-12-29-read-png-pages-design.md` ("the design"). Read it whole. All its decisions are taken.

**Issue:** 98, closed by the second pull request. **Two pull requests**. The second branch starts from the first, without waiting for its merge. Its pull request goes to that branch, and to `develop` once the first is merged:

| | Branch | Title |
|---|---|---|
| 1. Tasks 1 to 3 | `feature/compare-comics-by-rule` | `refactor: compare comics by one rule, ready for a second fingerprint` |
| 2. Tasks 4 to 13 | `bugfix/read-png-pages` | `fix: tell comics with PNG pages apart by their whole pages, which makes the next scan longer, once` |

The first is `refactor:` because nobody who runs Tankobox notices it, so it must not be in the changelog.

## Global Constraints

- **Built at the same time as #106 and #96,** each in its own worktree, **and merged after** #106's backup before an upgrade and both pull requests of #96. The migration is `0017` from the start, as `0016` is #96's. Its `down_revision` is `0015` until Task 12.
- `v1:` is unchanged, byte for byte. `v2:` exists only for a comic with a page whose name ends in `.png`, in capitals or not.
- Recipe: one line for each page in reading order, each ending in a line feed; the SHA-256 of all of it as UTF-8. `<size>:<crc>`, and in `v2:` for a PNG page `<size>:<crc>:<sha256>`. 8 and 64 lower-case hex digits.
- Pages `1.jpg` holding `a` and `2.PNG` holding `b` give:

```
v1:ea069ab7477c65108ede10586530b2d50d1b90a68e1898de78a3677d6c186f84
v2:ede1fa2a66976b9be145f828606efde7a5ba39d45ba36a48457fbe3b4d33e970
```

- No comic id, progress, history or edit changes in the upgrade. The last part never marks a comic missing or damaged, and never moves one.
- The last part works for 600 seconds, then finishes the comic it is at.
- The upgrade reads nothing outside the database.
- `application/` and `domain/` import what `tests/unit/test_layers.py` allows, and no more.
- `CLAUDE.md` and `AGENTS.md` change together. Each pull request first gets its entry in `TODO.md`. Every commit has its `SUMMARY.md` entry first, and no co-author or AI lines.
- Tests and trials use invented comics only, never anything under `data/`.

## Review Focus

Not spelled out by the design, and likely to bite. Each has a test in the task given.

1. **A comic that can't be looked into, scan after scan.** It must not use up every turn before the others, nor queue scans without end (Task 9).
2. **No `unar`, or a hanging one, and a compressed CBR with PNG pages.** It opens and scans today. It must not become unreadable (Tasks 5 and 8).
3. **Two pages on screen when the fingerprint changes.** No notice, no jump to one page, no lost place (Task 7).
4. **"Cancel scan" during a comic of 2 GB.** It stops within a page, not at the end of the comic (Tasks 5 and 9).
5. **Thousands of copies of one comic.** Matching must not take time by the square of their number (Task 2).

## Decisions made here

- **One type, `Identity`,** instead of two strings passed side by side.
- **"Tried" is stored as an empty string.** `comic.index_fingerprint` is `NULL` if nobody has looked, and `''` if a try came to nothing: too slow, no program, unreadable, or not the pages on record. Both mean "not looked at yet". `NULL` goes first. So "tried again after all others" [G6] needs no second column.
- **Another scan is queued only if one comic was settled in this turn.** Failures alone never queue one.
- **What the last part looks at comes from the list loaded at the start of the scan,** without what this scan read. So there is no new query, and a comic that was too slow just now is not tried twice in one scan.
- **The whole library for the added rule [G2]** is a note, kept in memory, of every full fingerprint seen: those on record at the start, and those read since. It also covers comics written in earlier batches. Refusing a match too often is the safe side.
- **Size and time are checked again [G7]** only for comics with a PNG page. The others are read as quickly as today.
- **When serving pages, "may be the same" is not enough.** If a full reading is needed, it must give the full fingerprint on record. Otherwise the answer is `file_changed`, and a scan is queued, as today.
- **A 304 is only given for the current fingerprint.** An address with the old one gets the picture anew, as what the browser holds may be the other comic's.
- **The reader keeps the address it began with** while the server still accepts it. So nothing is fetched again when the fingerprint changes under it. If a page was refused before that, it takes the new address, or that page would never be asked for again.
- **The reader compares files in a fourth place,** `Saver.save` in `useProgress.ts`. Without it, an unsent "finished" would be dropped there.
- **A comic that is read again because its size or time changed, and is too slow just then,** goes back to its index fingerprint until the next scan. Today's odds hold for it meanwhile.
- **The storage goes away in the last part:** the library is marked offline, as when that happens earlier in a scan.

**Tried for this plan,** in a copy outside the repository: the fixed values above came out of a CBZ, a CBR (both kinds), a CB7 and a folder. The scanner with Tasks 8 and 9 passed 460 random trials without a failure: half with comics put back to the old fingerprint, about 4,000 times in all, and half with pairs of the same index fingerprint. 160 of them ran before the note of the whole library was kept in memory, 300 after. `test_scanning.py` passed but for the test named in Task 4. Stopping after the time, a comic that is too slow, storage that goes away, a file that changes meanwhile and a cover that can't be drawn did what Tasks 8 and 9 say. The last part took 1 ms a comic for 2,000 one-page comics without PNG, with one write each. `test_images.py` passed with Task 6's check, and the reader's tests with Task 7's change, with two new ones: finishing while the fingerprint changes, and a page refused just before.

---

# Pull request 1

### Task 1: A known start

This plan was written against `develop` at 9728eaa. #96 changes the scanner too, and is built at the same time in another worktree. Don't wait for it: Task 12 brings the two together.

- [ ] **Step 1: Run** `uv run pytest tests/integration/test_scanning.py tests/integration/test_scan_fuzz.py -q`. Expected: all pass, before anything is changed.

---

### Task 2: One rule for "may be the same"

**Files:**
- Create: `src/tankobox/domain/identity.py`
- Modify: `src/tankobox/domain/scan_plan.py`
- Test: `tests/unit/test_identity.py` (new), `tests/unit/test_scan_plan.py`

**Interfaces:**
- Produces, in `domain/identity.py`:

```python
@dataclass(frozen=True)
class Identity:
    """What a comic's pages are known by."""
    index: str
    full: str | None = None
    @property
    def key(self) -> str: ...            # the full one, or else the index one

def may_be_same(one: Identity | None, other: Identity | None) -> bool: ...   # False with None
def identity_of(fingerprint: str | None) -> Identity | None: ...
```

- Produces, in `domain/scan_plan.py`:

```python
def match_moves(
    new: Mapping[str, Identity], left: Mapping[int, Identity], missing: Mapping[int, Identity],
    seen: Mapping[str, Collection[str]] = MappingProxyType({}),   # index -> every full one known
) -> dict[str, int]: ...
```

- [ ] **Step 1: Write the failing tests.** `OLD = Identity("v1:i")`, `X = Identity("v1:i", "v2:x")`, `Y = Identity("v1:i", "v2:y")`, `OTHER = Identity("v1:j")`.

`test_two_may_be_the_same_unless_both_are_known_and_differ`, for each pair in both orders: `OLD, OLD` yes; `OLD, X` yes; `X, X` yes; `X, Y` no; `OLD, OTHER` no; `X, None` no; `None, None` no.

`test_which_comic_is_at_which_path`, one parameter each, with the paths of `new` also in reverse order:

| `new` | `left` | `missing` | `seen` | Moves |
|---|---|---|---|---|
| b: X | 1: X | | | b: 1 |
| b: X | 1: OLD | | | b: 1 |
| b: OLD | 1: X | | | b: 1 |
| b: X | 1: Y | | | none |
| b: X | 1: Y | 2: X | | b: 2 |
| b: X | 1: X, 2: Y | | | b: 1 |
| b: X | 1: X, 2: OLD | | | none |
| b: X, c: Y | 1: X, 2: Y | | | b: 1, c: 2 |
| b: X, c: Y | 1: OLD | | | none |
| b: X, c: X | 1: X | | | none |
| b: X | 1: OLD | 2: Y | | none |
| b: X | 1: OLD | | `v1:i`: `v2:y` | none |
| b: X | 1: OLD | | `v1:i`: `v2:x` | b: 1 |
| b: X | 1: X | | `v1:i`: `v2:y` | b: 1 |

`test_many_copies_are_matched_quickly`: 20,000 paths that all hold `X`, and one comic `OLD` that left. No moves, in under 2 seconds.

The three present tests of `match_moves` keep their cases, with each string made an `Identity`.

- [ ] **Step 2: Run** `uv run pytest tests/unit/test_identity.py tests/unit/test_scan_plan.py -q`. Expected: FAIL, no module `tankobox.domain.identity`.

- [ ] **Step 3: Implement.** For each path: the comics it may be in `left`, or, if there are none, those in `missing`. It must be exactly one, and exactly one path may be that comic. If either of the two has no full fingerprint, there is no match when `new`, `left`, `missing` and `seen` hold more than one full fingerprint with that index. Count by index and full fingerprint first, as comparing every path with every other took 0.4 s for 3,000 copies in the trial.

- [ ] **Step 4: Run them again,** with `tests/unit/test_layers.py`. Expected: PASS. The scanner does not type-check until Task 3, so commit with it.

---

### Task 3: The scanner and the folder check go by the rule

**Files:**
- Modify: `src/tankobox/application/ports/scanning.py`, `scan_reading.py`, `scanning.py`, `folder_change.py` (all in `application/`), and in Task 12 #96's "other pages"
- Test: the present tests

**Interfaces:**
- Consumes: Task 2.
- Produces: `KnownRecord.identity -> Identity | None`, a property; `Read.identity: Identity | None = None` in place of `Read.fingerprint`.

- [ ] **Step 1: Change each comparison** as the design's table says ("Which comic is which"). For now every `full` is `None`, so nothing may behave differently.

| Place | Becomes |
|---|---|
| `_sort`, `_left` | `may_be_same` |
| `_defer`: has another held file the comic of this path? | `may_be_same`. Keep the full ones held for each index in a set, `None` too, so as not to compare each with each |
| `_defer`: `ties`, `doubted`, and `self.thought` | `identity.index` |
| `candidates`, `_still_wanted`, `by_fingerprint` in `_prepare` | `identity.index` |
| `new`, `left`, `missing` in `_apply_moves`; `new`, `left` in `look_inside` | `Identity`, given to `match_moves` |
| `_content` | `read.identity.key` |

- [ ] **Step 2: Run** `uv run pytest tests/unit -q` and `uv run pytest tests/integration -q` side by side, then `TANKOBOX_FUZZ_TRIALS=1000 uv run pytest tests/integration/test_scan_fuzz.py -q`, `uv run mypy --strict src tests/memory_uow.py` and `uv run ruff check && uv run ruff format --check`. Expected: all pass, with no test of the scanner changed. A test there that needs changing means that behaviour changed: find out why.

- [ ] **Step 3: Commit:** `refactor(scan): compare comics by one rule`

- [ ] **Step 4: Before the pull request.** Run `uv run pytest --cov=tankobox --cov-fail-under=80`. One reviewer (Opus) on the whole branch, with this plan and the design, who is asked one thing above all: is there a comparison that now answers differently for a comic with one fingerprint? Fixes go into the same pull request. Open it, and say that issue 98 stays open, and that it is merged only after #96 and Task 12.

---

# Pull request 2

### Task 4: The column, and what it means

Start from the branch of pull request 1.

**Files:**
- Create: `migrations/versions/0017_index_fingerprint.py`
- Modify: `src/tankobox/domain/identity.py`, `src/tankobox/infrastructure/tables.py`, `application/ports/scanning.py`, `infrastructure/scan_repository.py`, `application/scanning.py` (`_content`)
- Test: `tests/unit/test_identity.py`, `tests/integration/test_db.py`, `test_scan_repository.py`, `test_scanning.py`

**Interfaces:**
- Produces:

```python
# Identity gets one more field, and a property
    settled: bool = field(default=True, compare=False)   # False: not looked at yet
    @property
    def stored_index(self) -> str: ...                   # the index one if settled, or else ""

def identity_of(fingerprint: str | None, index_fingerprint: str | None) -> Identity | None: ...

# ports/scanning.py: KnownRecord and FileContent get `index_fingerprint: str | None`
# after `fingerprint`, and ScanRepository gets:
def record_identity(self, comic: KnownComic, before: str, identity: Identity) -> bool: ...
```

- [ ] **Step 1: Write the failing tests.**

| Test | Asserts |
|---|---|
| `test_an_identity_is_read_back_as_it_was_stored` | `identity_of(i.key, i.stored_index) == i`, and the same `settled`, for: index only, both, and not settled. `NULL` and `""` both give `settled=False` and no full one |
| `test_only_pdfs_have_been_looked_at_after_the_upgrade` (`test_db.py`) | A database of `0015`, made with `library_of_revision`, with a CBZ, a PDF, a PDF never read, and a missing CBR. After `upgrade()` only the read PDF has `index_fingerprint`, equal to its `fingerprint`. Every other value of every comic is as before |
| `test_the_upgrade_needs_only_the_database` (`test_db.py`) | The same database alone in an empty folder, moved there after it was made: `upgrade()` works, and the folder holds only the database's own files |
| `test_an_identity_is_written_only_to_the_comic_it_was_made_for` (`test_scan_repository.py`) | True, and both values written, for a match. False, and nothing written, if any one of these is another: id, `relative_path`, size, time, `fingerprint`, a status that is not present, an `index_fingerprint` that is set |
| `test_a_try_that_came_to_nothing_is_noted` | With `Identity(before, settled=False)`: `fingerprint` as it was, `index_fingerprint` `""` |

  Tests that hold the migration number: in `test_db.py`, `add_migration` and `test_a_failed_upgrade_changes_nothing` say `0015`, now `0017`. In `test_scanning.py`, `test_a_scan_writes_the_title_keys_that_the_upgrade_does` puts an old database back by hand, and must also drop `comic.index_fingerprint`. Then `grep -rn 0015 tests`, for any other that means the newest. In `test_scan_repository.py`, `FILE` gets the new value.

- [ ] **Step 2: Run them.** Expected: FAIL.

- [ ] **Step 3: Implement.** The column is `String`, nullable, without an index. The migration sets it for `format = 'pdf'` in one statement, and its docstring says what `NULL` and `''` mean. It imports nothing of ours. `_set_content` writes it; `mark_damaged` leaves both as they are. `_content` takes it from `read.identity.stored_index`. Until Task 8, `_read_comic` gives `Identity(…, settled=False)`, so that no comic counts as looked at that was not.

- [ ] **Step 4: Run** `uv run pytest tests/unit tests/integration -q`, mypy and ruff. Expected: all pass, `test_models_match_migrations` too.

- [ ] **Step 5: Commit:** `feat(scan): make room for a second fingerprint`

---

### Task 5: Readers give both

**Files:**
- Modify: `src/tankobox/domain/pages.py`, `application/ports/comics.py`, `infrastructure/archives/base.py`, `infrastructure/archives/pdf.py`, and every caller of `fingerprint()`: `scan_reading.py`, `folder_change.py`, `images.py`, `cover_job.py`
- Test: `tests/integration/test_archives.py`, `test_archives_rar.py`, `test_archives_folder.py`, `test_archives_pdf.py`

**Interfaces:**
- Produces:

```python
def is_png(name: str) -> bool: ...                       # domain/pages.py, by the name's ending

# ComicReader, in place of fingerprint()
def index_fingerprint(self) -> str: ...                  # what fingerprint() gives now
def identity(self, stopped: Callable[[], bool] = lambda: False) -> Identity: ...
```

  `identity` raises `UnpackTimeoutError` if a page took too long, `MissingToolError` if a program is missing, and `AbortedError` once `stopped()` is true. What it gives is always settled.

- [ ] **Step 1: Rename** `fingerprint()` to `index_fingerprint()` in the readers, their callers and the tests, `fingerprint` in `tests/archive_support.py` and `prints` in `test_scan_fuzz.py` among them. Run the tests: all pass.

- [ ] **Step 2: Write the failing tests.**

| Test | Given | Asserts |
|---|---|---|
| `test_the_recipe_of_both_fingerprints_is_fixed` | The two pages of Global Constraints in each of `make_cbz`, `make_cb7`, `make_folder`, `make_rar4`, `make_rar5` (with the fixture `unar`) | Both fixed values |
| `test_a_comic_without_png_pages_has_one_fingerprint_and_no_page_is_read` | CBZ, CB7, RAR with `1.jpg` | `full is None`; `read_page` and `_read_pages` are not called |
| `test_two_comics_that_differ_in_one_png_page_have_different_identities` | Two CBZ with PNG pages of the same size and CRC-32. Make the pair in the test: PNGs of 16 by 24 noise, not compressed, in one `IDAT`, until two have the same CRC-32 (about 300 are needed) | The same `index`, another `full` |
| `test_a_pdf_has_only_the_fingerprint_of_its_file` | `make_pdf` | `Identity(index_fingerprint())` |
| `test_a_damaged_png_page_leaves_only_the_index_fingerprint` | A stored CBZ, with one byte of a PNG page changed | `full is None`, `settled` |
| `test_a_png_page_that_takes_too_long_is_not_settled` | `solid.cbr`, `fake_unar` that sleeps, `UNAR_TIMEOUT` 0.2 | `UnpackTimeoutError` |
| `test_a_missing_program_is_not_settled` | `rar5.cbr`, `rar.UNAR` a name that does not exist | `MissingToolError`; `index_fingerprint()` still works |
| `test_a_folder_is_read_once_for_both` | Three PNG pages | Each page is read once, and `unchanged` still notices another page |
| `test_reading_stops_between_pages` | `stopped` true from its second call on, CBZ of 5 pages | `AbortedError`, after at most 2 pages |

- [ ] **Step 3: Run them.** Expected: FAIL, no attribute `identity`.

- [ ] **Step 4: Implement in `ArchiveReader`.** No PNG page, or a PDF: only the index one. CBZ: `_page_or_none` for the PNG pages, and those without a CRC-32, counted against `max_unpacked_bytes` as `read_pages` does. Others: one run of `read_pages()`, which also fills `_summed`. A page that is `None` while `_timed_out` is set raises `UnpackTimeoutError`; one without a CRC-32 raises `UnreadableComic`, as now; a PNG page leaves only the index one.

- [ ] **Step 5: Run** `uv run pytest tests/integration -q -k "archives or images or scan or folder_change"`, mypy and ruff. Expected: all pass.

- [ ] **Step 6: Commit:** `feat(archives): work out a fingerprint from whole PNG pages`

---

### Task 6: Pages, covers and saves accept both

Before the scanner writes any `v2:`, so that every commit works.

**Files:**
- Modify: `application/ports/images.py` (`ComicFile`), `infrastructure/comic_file_repository.py`, `application/comic_files.py`, `images.py`, `cover_job.py`, `web/routes/images.py`; `application/ports/catalog.py` (`ComicRecord`), `infrastructure/catalog_repository.py`, `application/catalog.py`, `web/routes/comics.py`; `web/src/api-types.ts` (generated)
- Test: `tests/integration/test_images.py`, `test_catalog_api.py`, `test_comic_file_repository.py`, `tests/unit/test_cover_failures.py`

**Interfaces:**
- Consumes: `Identity`, `identity_of`, `ComicReader.identity`.
- Produces: `ComicRef.identity -> Identity | None`; `is_still(comic: ComicReader, ref: ComicRef) -> bool` in `comic_files.py`; `index_fingerprint: str | None` in the answer of `GET /api/comics/{id}`.

- [ ] **Step 1: Write the failing tests.** `older(scan, comic)` puts a comic back: `fingerprint` becomes the index one, `index_fingerprint` `NULL`.

| Test | Asserts |
|---|---|
| `test_a_page_is_shown_without_reading_the_whole_comic` | A settled PNG comic in a CBZ: page 1 is served, and `ArchiveReader.identity` was never called. The same for its cover job |
| `test_a_comic_not_looked_at_yet_is_shown_and_gets_its_cover` | After `older`: page and cover job work, and the cover is under `v1` |
| `test_a_touched_file_is_read_in_full_before_it_is_shown` | Only the time changed: 200, and `identity` was called once |
| `test_another_comic_with_the_same_index_is_not_shown` | The pair of Task 5, the second put over the first with another time: 409 `file_changed`, nothing in the cache, a scan is queued. The same for the cover job: no cover |
| `test_a_full_reading_that_is_too_slow_does_not_call_the_file_changed` | Time changed, `identity` raises `UnpackTimeoutError`: 503 as for a slow unpack today, and no scan is queued |
| `test_an_answer_names_the_fingerprint_it_was_asked_for` | Cover, pages and page, with `v` the index one and the full one: the `ETag` begins with it. Only the full one is `immutable`. Any other `v`: named and kept as today |
| `test_the_old_fingerprint_never_gets_a_304` | `If-None-Match` with the index one, on a comic that has a full one: 200 |
| `test_a_page_is_saved_under_either_fingerprint` | `PUT …/progress` with `v` the index one, then the full one: 200 both. Another: 409 `file_changed` |
| `test_a_comic_names_both_its_fingerprints` | Settled: both. After `older`, or with `""`: `index_fingerprint` is `fingerprint`. Never read: both `null` |

  `replace_after_fingerprint` in `test_images.py` must now replace `FolderReader.identity`.

- [ ] **Step 2: Run them.** Expected: FAIL.

- [ ] **Step 3: Implement.** `is_still`: a folder is read once, with `identity()`. For the rest the index one must be equal first, and that is enough if the record has no full one, or the file's size and time are `ref.stamp`. A full reading must then give the full one on record. Errors pass through, as `images.py` and `cover_job.py` already have an answer for each. In `routes/images.py`, one function says which fingerprint an answer names; `_unchanged` is asked only if that is the current one.

- [ ] **Step 4: Run** `pnpm --dir web gen:api`, `uv run pytest tests/unit tests/integration -q`, mypy and ruff. Expected: all pass.

- [ ] **Step 5: Commit:** `feat(images): accept both fingerprints of a comic`

---

### Task 7: The reader knows its comic by either

**Files:**
- Create: `web/src/reader/comicFile.ts`, `web/src/reader/comicFile.test.ts`
- Modify: `web/src/reader/useProgress.ts`, `web/src/routes/reader.tsx`, `web/src/test/server.ts` (`index_fingerprint` in `detail` and wherever a comic is made)
- Test: `web/src/routes/reader.test.tsx`, `progress.test.tsx`, `web/src/reader/useProgress.test.ts`

**Interfaces:**
- Produces:

```ts
export type ComicFile = Pick<Schemas['ComicDetail'], 'fingerprint' | 'index_fingerprint'>
export function sameComicFile(one: ComicFile, other: ComicFile): boolean  // the design's test
```

  `Place.file: ComicFile` replaces `Place.fingerprint`, and `save(page, finished, file, reading)`. (`sameFile` in `usePreload.ts` is something else, and stays.)

- [ ] **Step 1: Write the failing tests.** In the present ones, a comic whose file is replaced gets `index_fingerprint: 'f2'` beside `fingerprint: 'f2'`. In the new ones, only `fingerprint` changes, to `'full'`, and the server takes both.

| Test | Asserts |
|---|---|
| `sameComicFile` | The seven pairs of Task 2, in both orders, two comics never read (`null`) being the same as now |
| `a comic finished while its fingerprint changes is marked as read` | `End` pressed, then the comic is asked for again and has `'full'`: the last save has `finished: true`, and no notice is shown |
| `an unsent end survives a turn back while the fingerprint changes` | The first save fails, the fingerprint changes, one page back: the next save still has `finished: true` |
| `pages on screen stay as they are when only the fingerprint changes` | Two pages side by side: both stay, no page and no sizes are asked for again, and no address has `v=full` |
| `a place not saved yet is found again after the fingerprint changed` | Closed and opened again with `'full'`: the reader opens at the place |
| `a comic read again under another name is loaded under it` | From `'full'` back to only the index one: pages are asked for with that one, no notice, the same place |
| `a page refused just before only the fingerprint changes is asked for again` | 409 `file_changed` for a page, then the comic has `'full'`: the page is shown, under `v=full`, no notice, and the comic is no longer asked for again and again |
| `a replaced file is still noticed` | Both change: the notice, and nothing finishes the new file. The present tests cover most of it |

- [ ] **Step 2: Run** `pnpm --dir web test --run src/reader src/routes`. Expected: FAIL.

- [ ] **Step 3: Implement.** `sameComicFile` goes in four places: in `useProgress.ts`, `save` (`before`) and `check` (`replaced`); in `reader.tsx`, the waiting place, and `file`. `gone` stays the comic's `fingerprint`, compared as now: any change of it ends the wait.
  - In `check`, a place in the same file is sent with the names the server has now. Without that, a refused save would be refused for ever.
  - In `reader.tsx`, `file` is the `ComicFile` the reader began with. Addresses, the sizes' query key and saves use it, until its `fingerprint` is neither of the comic's two, or `gone` is set and is no longer the comic's `fingerprint`. Then the comic's is taken. The notice, `setTurns(0)` and `setAtEnd(false)` come only if it is not the same file.

- [ ] **Step 4: Run** `pnpm --dir web test --run`, `lint`, `typecheck` and `build`. Expected: all pass.

- [ ] **Step 5: Commit:** `feat(reader): keep the place when a comic's fingerprint changes`

---

### Task 8: A scan reads PNG pages in full

**Files:**
- Modify: `application/ports/storage.py`, `infrastructure/storage.py`, `application/listing.py`, `scan_reading.py`, `scanning.py`, `folder_change.py`
- Test: `tests/integration/test_storage.py`, `test_scanning.py`, `test_folder_change.py`

**Interfaces:**
- Produces:

```python
# Storage
def files_at(self, disk_path: str) -> list[DiskFile]: ...
    # the file itself, or the files directly in the folder, as walk gives them
# listing.py
def look_again(storage: Storage, comic: DiskFile) -> DiskFile: ...   # as find_comics would give it now
# scan_reading.py
def identify(comic: ComicReader, stopped: Callable[[], bool] = lambda: False) -> Identity: ...
    # too slow, or no program: Identity(comic.index_fingerprint(), settled=False)
```

- [ ] **Step 1: Write the failing tests.** `older(env, *paths)` in `test_scanning.py` puts comics back as in Task 6, all without `paths`.

| Test | Asserts |
|---|---|
| `test_a_file_is_looked_at_alone` (`test_storage.py`, on `backend`) | A file: its size and time. A folder: its files, without hidden ones, links and folders. Gone: `StorageUnavailable`. Outside: `PathOutsideRoot` |
| `test_a_comic_looked_at_again_is_as_the_listing_gave_it` (`test_scanning.py`) | For a CBZ and a folder with a `ComicInfo.xml`, `look_again` equals what `find_comics` gave. It is another after a page changed |
| `test_a_new_comic_gets_both_fingerprints` | With PNG: `v2:` and `v1:`. Without: the same twice. A PDF: the same twice. The cover is under `fingerprint` |
| `test_two_comics_with_the_same_index_are_two_comics` | The pair of Task 5. One renamed and the other put in its place, with progress: each keeps its own |
| `test_a_comic_in_its_place_shows_that_the_index_cannot_be_trusted` | Old record A (`older`), B with the same index in its place, looked at. A's file is renamed: the new name is a new comic, A is gone and keeps its progress. The same with B added in the same scan, `BATCH` 1 |
| `test_a_comic_too_slow_to_read_is_there_all_the_same` | `identity` raises `UnpackTimeoutError`, then `MissingToolError`: present, `v1:`, `index_fingerprint` `""`, no line in the job's problems |
| `test_a_file_that_changes_while_it_is_read_is_still_arriving` | Time changed inside `identity`, for a CBZ and a folder: no comic, one line "It changed while it was being read, so it may still be arriving.", in `unread_files`. The next scan adds it. A CBZ without PNG: added at once |
| `test_a_moved_comic_not_looked_at_keeps_its_progress` | `older`, renamed: the same id and progress, both fingerprints |
| `test_a_replaced_comic_not_looked_at_is_judged_as_before` | `older`, other pages at its path: the record takes them, as today |
| `test_looking_inside_goes_by_whole_pages` (`test_folder_change.py`) | The pair in the new folder under new names: each is found. With one record put back to the old fingerprint: that one is not |
| `test_looking_inside_can_be_stopped_between_pages` (`test_folder_change.py`) | The job is stopped at page 2 of 50: at most a few more pages are read, the job is queued again, nothing is recorded |

- [ ] **Step 2: Run them.** Expected: FAIL.

- [ ] **Step 3: Implement.**
  - `files_at`: `resolve_inside`, then the details without following a link. A folder goes through `_Tree.read`, so the rules of `walk` hold. `find_comics` and `look_again` share the code that makes a folder's `DiskFile`.
  - `_read_comic`: `identify`, then, if any page `is_png`, `look_again`; another size or time gives `Failed` with the line above, before a cover is drawn. `AbortedError` gives no log line.
  - `scanning.py`: a note `dict[str, set[str]]` of the full fingerprints seen for each index, filled from `_load()` at the start and in `_sort` from every result, given to `match_moves` as `seen`.
  - `read_all` already has an event, `stopped`, that it sets when it ends, and gives to `_read_comic`. That goes to `identify` too.
  - `look_inside`: `seen` is made of all the library's records and the files read. `stopped` calls `ctx.raise_if_cancelled()` at most every half second and gives `False`. Its `JobStopped` passes through `identity`.

- [ ] **Step 4: Run** `uv run pytest tests/unit tests/integration -q`, mypy and ruff. Expected: all pass.

- [ ] **Step 5: Commit:** `feat(scan): read PNG pages in full`

---

### Task 9: The last part looks into comics already scanned

**Files:**
- Modify: `application/scan_reading.py`, `application/scanning.py`
- Test: `tests/integration/test_scanning.py`, `test_tidying.py`

**Interfaces:**
- Consumes: `identify`, `look_again`, `record_identity`, `queue_scan`, `JobQueue(uow)`.
- Produces, in `scanning.py`: `LOOK_SECONDS = 600.0` and `_Scan._look_into(everything, found, read_now)`; in `scan_reading.py`:

```python
@dataclass(frozen=True)
class Looked:
    identity: Identity | None = None   # None: could not be worked out this time
    changed: bool = False              # the file changed meanwhile: leave it as it is
    check_storage: bool = False        # the library may have gone

def look_all(
    storage: Storage, comics: Iterable[tuple[DiskFile, str]],   # with the fingerprint on record
    covers: CoverStore, drawing: Drawing, open_comic: OpenComic, check: Callable[[], None],
) -> Iterator[Looked]: ...
```

- [ ] **Step 1: Write the failing tests.** `kept(env)` is ids, progress, history, fields and edits by path.

| Test | Asserts |
|---|---|
| `test_comics_already_scanned_get_both_fingerprints` | CBZ, CBR, CB7, folder, PDF, one without PNG, after `older`: `kept` is the same, both fingerprints are as a first scan gives them, each has its cover. The scan after opens nothing |
| `test_the_last_part_says_how_far_it_is` | The job's message is "Looking into comics", `done` and `total` are counted. With nothing to look into, the message stays "Reading comics" |
| `test_what_is_not_there_keeps_its_old_fingerprint` | Missing, damaged, and unreadable comics after `older`: unchanged. Each gets both once its file is back, with its progress |
| `test_an_offline_library_is_not_looked_into` | After `older` and `drop_share`: nothing changed |
| `test_another_scan_goes_on_where_the_time_ran_out` | `LOOK_SECONDS` 0, three comics: one is done, and one scan waits, behind another library's that waited before. After three scans in all, every comic is done and none waits |
| `test_failures_alone_queue_no_scan` | `LOOK_SECONDS` 0, all unreadable: no scan waits |
| `test_a_comic_that_was_too_slow_comes_last_next_time` | One raises `UnpackTimeoutError`: `""`, no line in the problems. Next scan it is opened last, and gets both |
| `test_a_comic_that_is_not_the_one_on_record_is_left_alone` | Other pages with the size and time of the old ones: `fingerprint` as it was, `""` |
| `test_a_cover_that_cannot_be_drawn_does_not_stop_the_upgrade` | `save_cover` raises `ENOSPC`: both fingerprints written |
| `test_a_cover_there_already_is_used` | As after going back to an older backup: covers under the `v2:` names are there, then `older`. They are not drawn again, and stay |
| `test_an_old_cover_is_removed_once_no_comic_has_it` (`test_tidying.py`) | Its `v1:` cover is there until the new one is, and gone after the scan |
| `test_the_storage_goes_away_in_the_last_part` | `drop_share` at the second comic: the first is done, the others are as before, none is missing, the library is offline. Once it is back, all are done |
| `test_a_comic_removed_or_replaced_meanwhile_is_not_written` | Removed by hand, or its size changed on record, while it is read: no error, not written |
| `test_a_file_that_changes_while_it_is_looked_into_waits` | Time changed inside `identity`: `NULL` still, no problem line. The next scan reads it as changed |
| `test_a_scan_can_be_cancelled_while_a_comic_is_looked_into` | The job is cancelled during page 2 of 50: at most a few more pages are read, nothing is written |

- [ ] **Step 2: Run them.** Expected: FAIL.

- [ ] **Step 3: Implement `look_all`.** One comic at a time in a pool of one thread, each started only when it is asked for, so that the caller can stop between two. While it waits, `check` every `_CHECK_SECONDS`, and an event for stopping, set at the end, as in `read_all`. For each: `index_fingerprint()` must be the one on record, else `Looked()`; `identify`; `look_again` as in Task 8; the cover with `_cover`, only if `key` is another than on record. `UnreadableComic` and `MissingToolError` are `Looked()` once `check_still_there` passes; an `OSError` has `check_storage`; anything else is logged, and `Looked()`.

- [ ] **Step 4: Implement `_look_into`,** called at the end of `_run`. It takes comics that are not settled, have a fingerprint, are present, are listed with the size and time on record, and were not read in this scan; first `NULL`, then `""`, each by id. After each: with `check_storage`, look at the storage at once, not only once a second; `_same_root()`; then one write transaction with `self.library(repos)` and `record_identity`. `Looked()` writes `Identity(before, settled=False)`, and `changed` nothing. Once `LOOK_SECONDS` have passed and comics are left: if one was settled, `queue_scan` in a write transaction, and end. Measure with `time.monotonic()`.

  The module's docstring says that marking comics missing is the last thing *decided*, and what comes after.

- [ ] **Step 5: Run** `uv run pytest tests/integration -q`, mypy and ruff. Expected: all pass.

- [ ] **Step 6: Commit:** `feat(scan): look into comics scanned before`

---

### Task 10: Random scans

**Files:**
- Modify: `tests/integration/test_scan_fuzz.py`

- [ ] **Step 1: Add two tests,** each with its share of `TANKOBOX_FUZZ_TRIALS` through `seeds`:
  - `test_records_follow_their_files_during_the_upgrade[first|second]`: before a round, with a chance of 7 in 10, some or all settled comics are put back to the old fingerprint. While a round runs, a record may have either; `settle` compares by the index one, as each of these comics has its own. After `settle`, every file's comic has both.
  - `test_comics_with_the_same_index_are_never_confused[first|second]`: the 24 originals are 12 pairs, made as in Task 5 and once for the module. Everything is scanned with both fingerprints from the start.

  `Faults.stop_at` goes up to 12 today. Raise it to 30 here, so that scans also stop in the last part, and add `UnpackTimeoutError` from `identity` to the faults of the first test.

  Pairs **and** old fingerprints together fail, as today: 71 of 80 trials. Nothing on record tells such comics apart. Say so in the docstring, and don't test it.

- [ ] **Step 2: See them catch a mistake.** With `may_be_same` made to compare only the index, the second test fails. With `seen` left out in `scanning.py`, `test_a_comic_in_its_place_shows_that_the_index_cannot_be_trusted` fails. Put both back.

- [ ] **Step 3: Run** `TANKOBOX_FUZZ_TRIALS=2000 uv run pytest tests/integration/test_scan_fuzz.py -q` in the background. Expected: all pass. In the trial, 100 of one kind took about half a minute, so this takes about half an hour.

- [ ] **Step 4: Commit:** `test(scan): scan at random during the upgrade`

---

### Task 11: The browser, the documents, a real upgrade

**Files:**
- Create: `tests/e2e/upgrade-while-reading.spec.ts`
- Modify: `web/e2e/server.ts`; `ARCHITECTURE.md`, `docs/user-guide.md`, `docs/superpowers/specs/2026-12-22-tankobox-design.md` (section 6), `CLAUDE.md`, `AGENTS.md`

- [ ] **Step 1: The browser test,** `a comic finished while a scan looks into it is marked as read`. `Server` gets `sql(statement: string): void`: `docker exec --user 1000:1000` with `python -c` and `sqlite3` on `/config/tankobox.db`. Set `move`, library added, comics put back to the old fingerprint. Open the first in the reader and turn one page. In a second tab press **Scan now** and wait for "Scan of Invented finished." Back in the first: `End`, then `Escape`. Asserts: "Read" and "Read once", no "was replaced", and `GET /api/comics/{id}` has a `fingerprint` that begins with `v2:`. Run `pnpm --dir web e2e --grep "looks into it"`. Expected: PASS in all three browsers.

- [ ] **Step 2: `CLAUDE.md` and `AGENTS.md`,** the same words in both [G10]:
  - "Scans mark comics missing as their very last step": the last step that decides anything. After it a scan looks into comics whose `index_fingerprint` is empty (`NULL`: never; `''`: tried), for at most 10 minutes, and queues another scan.
  - "A comic's identity across moves is its fingerprint": the two fingerprints, `domain/identity.py`, "may be the same", and which comparison goes by which: index only where a "maybe" makes the scan wait, read or ask; the test where something is decided. The added rule. The recipe never changes.
  - "Never store or serve a page before the opened file's fingerprint has matched": the index one with size and time; in full only if those differ, or for a folder.
  - In the lines on `v` (page images, and the reader): both are accepted, and only `fingerprint` is immutable.

- [ ] **Step 3: The other documents.** `ARCHITECTURE.md`: "Following moved files" says why PNG pages are read (their own checksums cancel out the archive's) and that a comic keeps its old fingerprint beside the new one, so a half-done upgrade is a normal state; "Scanning, and not losing things" has the last step; "Pages and covers" has the check. The main design: "Content fingerprint" and what follows it point to this design. The user guide, "Scanning": comics with PNG pages are read whole the first time, so that scan takes longer; after this update the next scan looks into every comic, once, in turns of 10 minutes, and comics can be read meanwhile.

- [ ] **Step 4: Upgrade for real, once.** In a new folder in the scratchpad, never with `data/`: start the version before this from `compose.example.yml`, with another name and port. A library of invented comics: CBZ, CBR, CB7, PDF, a folder, one without PNG. Read some, finish one, delete one file. Change to the new image. Afterwards: the same ids, progress and history; both fingerprints for all but the missing one; covers shown. Put the deleted file back under another name: it has its progress. Then put the backup made before the upgrade in its place, as the guide says (or, if part 1 of #106 is not in yet, a copy made by hand with Tankobox stopped), start again, and see the same. Write what was seen in the pull request, and remove only these containers and folders.

- [ ] **Step 5: Measure page 1,** on `develop` and here: one CBZ of about 200 MB in PNG, `GET …/pages/0?width=800`, the page cache emptied before each of 5 runs. Expected: no slower than now, within a tenth.

- [ ] **Step 6: Run** `uv run pytest tests/unit -q`. Expected: all pass, `test_agents_file.py` too. **Commit:** `docs: say how comics with PNG pages are told apart`

---

### Task 12: Together with #96

Everything before this is built without #96. Start this once both pull requests of #96 are in `develop`. If they are not, stop here and tell Rick that this waits for them. Both changes decide who keeps a comic's progress, so a merge without conflicts is not enough.

- [ ] **Step 1: Merge `develop`** into `feature/compare-comics-by-rule`, and that branch into `bugfix/read-png-pages`. No force push. In the first, only what belongs to Tasks 2 and 3 is changed.
- [ ] **Step 2: Read** #96's design (`docs/superpowers/specs/2026-12-29-progress-of-unreadable-comics-design.md`) and what it built, then put right what differs:

| Look at | What this plan relies on |
|---|---|
| `migrations/versions/` | `0016` is there. Set `down_revision` of `0017` to it, and let the tests of the upgrade in Task 4 start from `0016` |
| `_Scan` in `application/scanning.py`: `_run`, `_sort`, `_defer`, `_prepare`, `_still_wanted`, `_left`, `_apply_moves` | Each still compares fingerprints where the design's table says. List every other `fingerprint` in the file that #96 added |
| #96's rule in `domain/scan_plan.py` | It takes scan numbers, sizes, unreadable files and left-out names, and no fingerprint |
| Where #96 decides that a name holds "other pages" | It is a comparison of fingerprints. It becomes `not may_be_same(…)` |
| `_still_wanted` with #96's case 9 (a missing twin) | "Has an older missing copy" stays by index only |
| `application/same_comics.py` | It stores the new copy's file in the old record through `FileContent` or `replace_content`. It must carry `index_fingerprint` as well |
| Lines written after the last transaction | The last part of Task 9 comes after them |
| `reset` in `tests/integration/test_scan_fuzz.py` | It deletes the comics, so the new column needs nothing there |
| `migrate_to` | In `tests/old_database.py`, once part 1 of #106 is in |

- [ ] **Step 3: Stop and ask only if a rule no longer fits:** a comparison that is in neither of the design's two groups ("the test" or "index only"), or something that gives a comic's progress away without asking `match_moves` or "other pages".
- [ ] **Step 4: Write two more tests** in `test_scanning.py`. `test_a_png_comic_not_looked_at_is_not_other_pages`: a comic put back with `older`, its own file touched, beside a new unreadable file: the same id and progress, and no `kept_apart_id`. `test_a_joined_comic_has_both_fingerprints`: a pair of #96 whose new copy has PNG pages is joined: the old record has the `fingerprint` and `index_fingerprint` of the new file.
- [ ] **Step 5: Run,** on both branches, `uv run pytest tests/unit tests/integration -q`, mypy and ruff, and then `TANKOBOX_FUZZ_TRIALS=2000 uv run pytest tests/integration/test_scan_fuzz.py -q`, with the lasting faults of #96 and the two tests of Task 10. Expected: all pass. A failure is put right in the scanner, not in the test.
- [ ] **Step 6: Commit** the merge, then `test(scan): keep progress with both changes to the scanner`.

---

### Task 13: Before the pull request

- [ ] **Step 1: Run as CI does,** the first two side by side: `uv run pytest --cov=tankobox --cov-fail-under=80`, with at least 80% of the changed code covered; `pnpm --dir web test --run`, `lint`, `typecheck`, `build` and `check:api`; mypy and ruff; then `bash tests/e2e/test_container.sh` and `pnpm --dir web e2e`. The 20,000 comics of the `@scale` test have PNG pages: if its first scan is no longer "about half a minute", correct "How fast it is" in the user guide.
- [ ] **Step 2: One reviewer (Opus) on the whole branch,** with this plan and the design. Ask for a way that progress reaches another comic, and for a comparison that is not in the design's table. Fixes go into the same pull request.
- [ ] **Step 3: Open the pull request.** It says what the next scan will do, and what was seen in Task 11. Once it is merged, link it to issue 98 and close that.

## Not covered here

- A tab left open across the upgrade can lose one "finished", as the design says. Say so in the pull request.
- A NAS, a hard disk and a slow processor. The times for those are worked out, not measured.
- A compressed CBR with PNG pages that is really slow. A program that hangs stands in for it.
- PNG comics in cloud storage, which wait for the cloud plan. Comparing pages before a file is replaced, which is #107's.
