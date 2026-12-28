# What a killed or misconfigured container leaves in `/config`: implementation plan

**Goal:** half-written covers are removed at the next start, a folder in `/config` that Tankobox can't write to is named in the log with what to do, and no clean-up follows a link.

**Issue:** 84. **Branch:** `bugfix/config-leftovers`, to `develop`. No migration, no API change, no new setting.

**Pull request title:** `fix: remove half-written covers after a crash, and say how to fix config folders Tankobox can't write to`

**Execution:** one task after another, one commit each, then one reviewer.

## What happens today

Checked on `4748766`, by reading and with throwaway scripts.

| Left behind | Today |
|---|---|
| `thumbnails/ab/tmpXXXXXXXX.tmp`, from a cover (`image_drawing.py:141`) or the note of a failed one (`cover_job.py:116`) | Kept for good. `finally` removes it after an error, but not after `SIGKILL`. `stored()` lists only names that match `_COVER_NAME` (`image_drawing.py:128`), so the tidy-up never sees it. |
| `cache/pages/<comic>/*.tmp` | Removed at start by `PageCache._load` (`page_cache.py:61`). |
| The probe of `/config` (`supervisor.py:210`), what `djxl` works on (`jxl.py:162`) | Nothing in `/config`: the first has no name or loses it at once, the second is in `/tmp`. |

| Wrong owner | Today |
|---|---|
| A cover, note or cached page that can't be read, in a folder of ours | Made again and replaced, by commit `67a2f9b`, which came after the issue. Tests at `test_images.py:1376-1486`. Nothing to do. |
| A folder in `thumbnails` or `cache`, started as root | Given back by `entrypoint.sh`, so a changed `PUID` is repaired. |
| The same with `--user`, or where `chown` is refused | Not repaired. Covers: 503 `cover_failed` and **nothing in the log** when one is asked for, and a traceback for each comic in a scan. Pages: served but not kept, with a traceback for each page. Nothing says what to do. |

**Links:** `PageCache._load` uses `is_dir()`, which follows them. A linked folder in `cache/pages` has its `*.tmp` files deleted at the other end. If `cache/pages` is itself a link, whole folders at the other end are deleted once they hold more than 2 GiB. Both were reproduced.

## Decisions

- **Old is told from new by when we look, not by age.** Only the worker writes in `thumbnails`, there is never a second worker (`supervisor.py`), and a file is left only when a process dies. So the worker clears them once, before its lanes start: nothing is being written then. No clock, lock or list of open files. It is how `PageCache` already does it.
- **Not in the tidy-up after a scan.** The cover job writes in another lane at that time, so an age would be needed, and a clock can jump.
- **Only names `mkstemp` makes** (`tmp`, eight of `a-z0-9_`, `.tmp`), only plain files, only in folders named by two hex digits. `part.tmp` stays, as an existing test asks.
- **Folders are opened with `O_NOFOLLOW`** and files removed by `dir_fd`, as `CoverFiles.remove` does.
- **A folder that can't be written to is reported, not repaired:** without root there is no safe way. One line at each start for covers (the worker) and one for pages (the web process). It names the first folder, how many there are, and the user from `os.geteuid()` and `os.getegid()`, as `PUID` means nothing with `--user`.
- **The `CoverStore` port does not change.** `worker/main.py` calls the class it builds.
- **Cost:** 29 ms for 20,000 covers in 256 folders on an SSD. It lists names and asks about folders, never about each file, so the entrypoint's choice to keep starting quick holds.

**Decided by Rick, 2026-12-27:** if `/config/cache` or `/config/cache/pages` is itself a link, it is not used, and the log warns (option A). Nothing outside `/config` can then be deleted, and pages are still served. Someone who linked it on purpose loses the cache, so pages open more slowly, until they mount that folder at `/config/cache` instead. Leaving such a link working was turned down, as folders at the other end can be deleted, which the issue rules out.

## Global constraints

- Tests first, and seen to fail. `mypy --strict` stays clean.
- Clean-up never fails a start: every `OSError` is logged and the worker goes on.
- No file is made, changed or removed outside `/config`, and no link is followed or removed by a clean-up.
- `CLAUDE.md` and `AGENTS.md` change together. An entry in `SUMMARY.md` before each commit.

## Review focus

- Anything that could write in `thumbnails` before the worker's clean-up is over: another lane, the web process, `reset-password`.
- A folder swapped for a link between listing and removing.
- A clean-up that raises and so keeps the worker from starting, which would end in the supervisor giving up.
- One line in the log, not one for each folder.

## Out of scope

- A link in `/config` with the exact name of a cover folder or of a comic's cache folder is still written through when a cover or page is saved. Only clean-ups change here.
- `.tankobox-probe-*` files in a library.

## Task 1: half-written covers are removed when the worker starts

**Files:** `src/tankobox/infrastructure/image_drawing.py`, `src/tankobox/worker/main.py`, `tests/integration/test_tidying.py`, `tests/integration/test_scanning.py`

**Interface:** `CoverFiles.tidy_at_start(self) -> None`. Its docstring says that nothing else may be writing covers. `run()` calls it where it builds `CoverFiles`, before `worker.start()`. Opening the two folders without following a link is shared with `remove`.

- [x] Tests first, in `test_tidying.py`:
  - `test_a_cover_left_half_written_by_a_killed_process_is_removed_at_start`: a child process saves a cover with `Path.replace` made to `SIGKILL` itself, and exits with -9. One `.tmp` is there; after `tidy_at_start()` the folder is empty, and the log says at `INFO` `unfinished covers removed: 1`. A real name from `mkstemp` keeps the pattern honest.
  - `test_tidying_at_start_removes_only_half_written_covers`: in `thumbnails/ab`, a cover, its `.failed` note, `part.tmp`, `tmpabcdefgh.tmp.bak`, a folder `tmpabcdefgh.tmp` and a link `tmpbbbbbbbb.tmp` to a file elsewhere; also `tmpabcdefgh.tmp` directly in `thumbnails` and in `thumbnails/notes`. All are still there, and so is the link's target.
  - `test_tidying_at_start_follows_no_link`, for `thumbnails` and for `thumbnails/ab` being a link to a folder that holds `tmpabcdefgh.tmp`: the file is still there.
  - `test_tidying_at_start_with_no_covers_yet_is_no_fault`: no `thumbnails`; no exception and no log.
  - `test_a_half_written_cover_that_cannot_be_removed_is_logged_and_the_rest_still_go`: `os.unlink` raises `OSError(EIO)` for the first of two; the second is gone, one `WARNING`, no exception.
- [x] In `test_scanning.py`, `test_the_worker_process_clears_half_written_covers_at_start`: as `test_the_worker_process_scans_at_start`, with a `tmpabcdefgh.tmp` in `thumbnails/ab`. It is gone once the comic is there.
- [x] Run them, see them fail: `uv run pytest tests/integration/test_tidying.py tests/integration/test_scanning.py -k "half_written or at_start"`.
- [x] Write it, see them pass, commit: `fix(covers): remove half-written covers when the worker starts`.

## Task 2: a folder that can't be written to is named, with what to do

**Files:** `src/tankobox/infrastructure/config_access.py` (new), `src/tankobox/infrastructure/image_drawing.py`, `src/tankobox/infrastructure/page_cache.py`, `tests/integration/test_tidying.py`, `tests/integration/test_page_cache.py`

**Interface:** `not_writable(what: str, folders: Sequence[Path]) -> str`, used by both. For example: `Tankobox runs as 4321:4321 and can't write to 3 folders of covers, such as /config/thumbnails/ab, so covers there can't be made. Stop Tankobox, then give your config folder to that user: sudo chown -R 4321:4321 config`

- A folder counts if `os.access` refuses to write or enter it, or if opening it raises `PermissionError`. `thumbnails` and `cache/pages` count too, or the nearest folder there is if they have not been made.
- In `_load` a `PermissionError` adds to this line in place of its own traceback. Any other `OSError` is logged as now. The log of a failed `put` stays: it is what tells of a folder that changes while Tankobox runs.

- [x] Tests first, skipped as root like the others:
  - `test_tidying.py`, `test_cover_folders_that_are_not_ours_are_named_once_at_start`, with modes `0o000` and `0o500` on `thumbnails/ab` and `thumbnails/cd`, and a half-written cover in `thumbnails/ef`: exactly one `WARNING`, with no traceback, holding `2 folders`, the path of `ab`, and `chown -R {geteuid()}:{getegid()}`. The one in `ef` is gone.
  - `test_page_cache.py`, `test_cache_folders_that_are_not_ours_are_named_once_at_start`, with the same modes on two comics' folders: one such `WARNING`, and a third comic's page is still found.
  - `test_page_cache.py`, `test_a_cache_that_cannot_be_made_is_named_at_start`: `cache` is `0o500` and `pages` is missing; one `WARNING` naming `cache`.
  - Both kinds: folders that are ours log nothing.
- [x] Run them, see them fail. Write it, see them pass, with `test_images.py` unchanged. Commit: `fix(config): name folders Tankobox can't write to when it starts`.

## Task 3: the page cache follows no link when it cleans up

**Files:** `src/tankobox/infrastructure/page_cache.py`, `tests/integration/test_page_cache.py`

- A folder in the root that is a link is passed over in `_load`.
- So is a link to a file in a comic's folder, neither removed nor counted (added while building, under "no link is followed or removed by a clean-up").
- When `root` or its parent is a link, one `WARNING` says to mount the folder at `/config/cache` instead. From then on `put` is `NO_ROOM`, `has` is False, `get` is None, and nothing is removed. `NO_ROOM` and not `FAILED`, as that is the way comics larger than the cache are already read, a page at a time.

- [x] Tests first:
  - `test_a_linked_folder_in_the_cache_is_left_alone`: `pages/link` leads to a folder with `a.tmp` and 2,000 bytes, limit 1,000. Both files and the link are still there, and a page of another comic is `STORED`.
  - `test_a_cache_that_is_a_link_is_not_used`, for the link being `pages` and being `cache`: the target holds `old/0` of 2,000 bytes and `old/a.tmp`, limit 1,000. After the start, `put("new", "0", b"x")` is `NO_ROOM`, `get("old", "0")` is None, `discard("old")` does nothing, `failing` is False, the target is as it was, and there is one `WARNING`.
- [x] Run them, see them fail. Write it, see them pass. Commit: `fix(images): follow no link when the page cache is cleaned`.

## Task 4: the container, and the documents

The changes to `test_container.sh` are written and pass `bash -n`, but have not been run, so their boxes and the last one stay open. The checks in the last box that need no Docker passed.

**Files:** `tests/e2e/test_container.sh`, `docs/user-guide.md`, `ARCHITECTURE.md`, `CLAUDE.md`, `AGENTS.md`, `TODO.md`, `SUMMARY.md`

- [ ] `test_container.sh`, in "covers and pages copied into /config as root are given back": before the folders are given to root, put `tmpabcdefgh.tmp` in the first folder of `thumbnails`. After the start, `logged "$RUN-restored" "unfinished covers removed: 1"`, and the file is gone.
- [ ] `test_container.sh`, a new step after "a changed PUID is followed", the last to use that volume: as root, give only `/config` itself and the files directly in it to `4321:4321`, then start with `--user 4321:4321`. It becomes healthy, and `logged` finds `chown -R 4321:4321`.
- [x] `docs/user-guide.md`, "Back up and restore": after the paragraph on single files, say that with `--user` Tankobox can't give files back, and that the log names the folders and the command. Also that `config/cache` can't be a link, and to mount the folder instead.
- [x] `ARCHITECTURE.md`, "Pages and covers": half-written covers are removed when the worker starts, before anything draws one.
- [x] `CLAUDE.md` and `AGENTS.md`, under "Page images": "Only the worker writes in `/config/thumbnails`. It removes half-written covers before its lanes start (`CoverFiles.tidy_at_start`), as nothing is being written then; anything else that writes there would break that. No clean-up in `/config` follows a link."
- [x] `TODO.md`, at the top, before the first commit:

  ```md
  ## [2026-12-27] Fix: What a killed or misconfigured container leaves in `/config`

  **Objective:**
  Half-written covers don't stay for good, and a folder with the wrong owner is explained (issue 84).

  **Approach:**
  As in `docs/superpowers/plans/2026-12-27-config-leftovers.md`: the worker clears half-written covers before its lanes start, each process names the folders it can't write to, and the page cache follows no link when it cleans up.

  **Tests:**
  A process killed while saving a cover, links in every place a clean-up looks, folders closed to us, and the container started with `--user` on another user's `/config`.

  **Risks & Tradeoffs:**
  It relies on only the worker writing covers. A folder with the wrong owner is reported and not repaired, as that needs root.
  ```

- [x] `SUMMARY.md`, one entry in the usual form for each commit. For task 1:

  ```md
  **Change Type:** Fix
  **Scope:** covers

  **Summary:**
  The worker removes half-written covers and notes from `/config/thumbnails` when it starts.

  **Rationale:**
  Before its lanes start nothing is being written, so no age or lock is needed. The tidy-up after a scan was not used, as the cover job writes at the same time.

  **Bug Fix Context (if applicable):**
  A cover is written to a `.tmp` file and renamed. A process killed in between left it, and the tidy-up looks only for finished covers and notes.

  **References:**
  - TODO.md: What a killed or misconfigured container leaves in `/config`
  - Issue: GH-84
  ```

- [ ] `uv run pytest --cov=tankobox --cov-fail-under=80`, `uv run ruff check`, `uv run ruff format --check`, `uv run mypy --strict src tests/memory_uow.py`, `bash tests/e2e/test_container.sh` (needs Docker). Commit: `docs(config): say what is cleaned at start and what to do about owners`.

## Done when

| The issue asks | Where |
|---|---|
| Old temporary cover files are removed | Task 1 |
| One still being written never is | Task 1: it runs before anything can write, once for each start |
| A file in the cache that can't be used is replaced or repaired, or the log says plainly what to do | Files: already replaced. Folders: given back by the entrypoint, or named by task 2 |
| Nothing outside `/config` is touched, and links are not followed | Tasks 1 and 3, with the limit under "Out of scope" |
