# A volume after a spaced dash: implementation plan

**Goal:** `Kaiju No. 8 - 12巻/c001.cbz` gives the series "Kaiju No. 8" and volume 12. A folder named with a range still gives no volume. Comics already scanned are corrected, with their progress kept.

**Issue:** 81. **Branch:** `bugfix/volume-after-dash`, from `develop`. **Pull request title:** `fix: keep a series' own number when a dash and a volume follow it`

## What is wrong

`_sets` (`src/tankobox/domain/filename.py:213`) takes two bare numbers with a spaced dash between them for a range whenever they rise. So "8 - 12巻" is a range, and `_from_folders` cuts the series before the 8. Only folder names go through `_sets`: the file `Kaiju No. 8 - 12巻.cbz` is read correctly today, and so is a folder with `No.8` and no space.

An unchanged file is not read again (`plan_scan`), so its name is not parsed again either. The one exception is `_Scan._rederive` (`application/scanning.py:305`): each scan parses again, without opening any file, the name of every comic whose `filename_type` is empty or of another library type.

## Decisions

**The rule.** A number is the title's own, and never the start of a range over a spaced dash, if the word "No" (any case, with or without its point) is before it, more of the title is straight before that word, and the number is more than 1.

- "Robot 8 - 12巻" and "Robot 11 - 20巻" have the same form, so both stay ranges: no volume, as today. See "Decided".
- "Robot No. 1 - 12巻", "No. 8 - 12巻" and "Robot - No. 8 - 12巻" may well be ranges numbered with "No.", so they stay as they are today. An empty volume is better than a wrong one.
- After a word for volume ("Volume", "Vol", "第", "全", "巻") the "No." numbers volumes, so the range stays. A word that ends in "no" after an accented letter is not "No.". Both found in review.
- A tight hyphen ("No. 8-12巻") and a wave dash always make a range, as today.
- Passing over "8 - 9" also finds the real range in "Kaiju No. 8 - 9-12巻", which today gives the series "Kaiju No. 8 - 9" and volume 12.

**Comics already scanned.** Migration 0013 empties `filename_type` for every path with 巻 in it. The next scan does the rest.

| | Work it out in the migration | Mark in the migration, read again in a scan (chosen) |
|---|---|---|
| Size | A frozen copy of the parser, the merge, the sort keys and the search text | One `UPDATE` |
| Ranking, locks, search rows, sort keys | All written a second time | `_describe` and `search_index.write` do them, in one transaction for each 500 comics |
| When | At the upgrade | The scan queued when the worker starts. A library that is offline is corrected when it is back |
| If the rules change again | The copy stays at the old rules | The scan always uses the newest |

A column for the version of the rules would do this for every later change too, but nothing needs it yet.

**Which paths.** The rule can only change a name with 巻 in it (true of all 48 names that changed among 600,000 random ones), and `relative_path` is NFC, so `LIKE '%巻%'` misses none. Names it marks needlessly get the same values again.

**Tried in a copy outside the repository:**

- 12,600 generated names (6 titles, single volumes and ranges, every dash): none wrong. Titles without "No." and with a range: no change.
- Upgrade, then scan: progress and history the same; user edits, locked fields and `ComicInfo.xml` values kept; missing and damaged comics corrected too; an offline library corrected when it came back; no good file opened.
- The whole Python suite with these changes and tests: 2,158 passed, 12 skipped. Without them, the tests named as failing below fail.
- 20,000 comics, all marked: 0.01 s to upgrade and 1.4 s to read again, in 40 transactions.

## Global constraints

- Tests first. One entry at the top of `SUMMARY.md` before each commit. Conventional Commits, with no co-author or AI lines.
- New test names use only the issue's examples or invented titles ("Robot"). Never open `data/`.
- No schema or API change. Only this story uses migration 0013.
- The migration imports nothing from `tankobox`.
- `CLAUDE.md` and `AGENTS.md` change together.

## Review focus

- A real range that now gives a volume. That is worse than the bug.
- A user edit, a locked field or a `ComicInfo.xml` value that changes.
- Progress, history or a comic id that changes.
- A pattern that is not linear in the length of the name.

## Task 1: the rule

**Files:** `src/tankobox/domain/filename.py`, `tests/unit/test_filename.py`, `TODO.md`, `SUMMARY.md`

- [x] Add the `TODO.md` entry below.
- [x] Tests first, all in a manga library with `/c001.cbz` after the folder, so each also gives `Number` 1.
  - Remove the "known limit" case, with its comment, from `test_parse_sets_and_folder_volumes`.
  - `test_a_number_the_title_calls_no_is_kept`:

    | Folder | Series | Volume |
    |---|---|---|
    | `Kaiju No. 8 - 12巻` | Kaiju No. 8 | 12 |
    | `Kaiju No. 8 – 12 巻` (en dash, written `\u2013`) | Kaiju No. 8 | 12 |
    | `Kaiju No 8 - 12巻` | Kaiju No 8 | 12 |
    | `Kaiju_No._8_-_12巻` | Kaiju No. 8 | 12 |
    | `Kaiju No. 10 - 12巻` | Kaiju No. 10 | 12 |
    | `怪獣No. 8 - 12巻` | 怪獣No. 8 | 12 |

  - `test_a_range_of_volumes_gives_no_volume`. The first three fail today; the others hold what must not change:

    | Folder | Series, and no volume |
    |---|---|
    | `Kaiju No. 8 - 9 - 12巻`, `Kaiju No. 8 - 9-12巻`, `Kaiju No. 8 - 9巻 - 12巻` | Kaiju No. 8 |
    | `Kaiju No. 8 - 第9-12巻`, `Kaiju No. 8 - v01-12`, `Kaiju No. 8 全12巻` | Kaiju No. 8 |
    | `Robot 8 - 12巻` | Robot |
    | `Casino 8 - 12巻` | Casino |
    | `Robot No. 1 - 12巻`, `Robot No. 8-12巻` | Robot No. |
    | `Robot - No. 8 - 12巻` | Robot - No. |
    | `No. 8 - 12巻` | No. |

  - Two more names in `test_hostile_names_are_parsed_quickly`: `"a no. 2 - 3 " * 25_000 + "巻/x"` and `"a no" + " " * 100_000 + "1巻/x"`.
- [x] Run `uv run pytest tests/unit/test_filename.py`: the six kept numbers and the first three ranges fail, nothing else.
- [x] Add the pattern beside `_SETS`, with a comment that says why a title and a number above 1 are asked for:

  ```python
  _TITLE_NUMBER = re.compile(rf"(?<=\w)\s*(?<![A-Za-z])no\.?\s*({_DIGITS})", re.I)
  ```

  In `_sets`, before the loop, `in_title = {m.start(1) for m in _TITLE_NUMBER.finditer(text) if float(m[1]) > 1}`. A match is passed over if `found["spaced"]` and either `found.start("first") in in_title` or the numbers do not rise. Correct the comment above `_MARK`, which says that a range needs only rising numbers.
- [x] Run it again: all pass. `uv run ruff check && uv run ruff format --check && uv run mypy --strict src tests/memory_uow.py`.
- [x] `SUMMARY.md` entry 1. Commit: `fix(domain): keep a title's own number before a dash and a volume`.

## Task 2: comics already scanned

**Files:** `migrations/versions/0013_volume_after_dash.py` (new), `tests/integration/test_db.py`, `tests/integration/test_scanning.py`, `src/tankobox/infrastructure/tables.py` and `src/tankobox/application/scanning.py` (comments only), `CLAUDE.md`, `AGENTS.md`, `SUMMARY.md`

- [x] Tests first.
  - `test_db.py`, `test_only_names_the_new_rule_may_change_are_marked_to_be_read_again`: at 0012, three comics with `filename_type` "manga" (`Kaiju No. 8 - 12巻/c001.cbz`; `/2/Kaiju No. 8 - 12巻/c002.cbz`, the placeholder path of a comic whose own went to another; `Saga 001.cbz`), each with a `Series` field, the first with progress. After `migrate_to(engine, "0013")` the types are `[None, None, "manga"]`, and `snapshot` is otherwise the same. It goes to 0013 and not to the newest, so that later migrations don't break it.
  - `test_db.py`: the two places that name `"0012"` as the newest (`add_migration` and `test_a_failed_upgrade_changes_nothing`) say `"0013"`.
  - `test_scanning.py`, under "Library type", `test_a_name_marked_to_be_read_again_is_corrected_and_keeps_progress`: a manga library, `Kaiju No. 8 - 12巻/c001.cbz` with `Publisher` in its `ComicInfo.xml`, scanned, on page 2 and once finished. Then put back what the old rule stored (series "Kaiju No.", no volume, old sort keys and search row) with `filename_type` empty, and scan. Expected: series "Kaiju No. 8" and volume 12 from the file name, publisher kept, sort keys and search row as after the first scan, same id, progress and history, and no file opened (`spy_open`). It needs `search_document` and `SqliteSearchIndex` to put the old search row back.
- [x] Run both files. The two tests that need 0013 to exist fail, and so do those that use `add_migration`. The scanning test passes already with Task 1 in place: it holds the behaviour the migration relies on. See it fail once with `Comic.filename_type.is_(None)` taken out of `typed_otherwise` (`infrastructure/scan_repository.py`), then put that back.
- [x] Write the migration: one `op.execute("UPDATE comic SET filename_type = NULL WHERE relative_path LIKE '%巻%'")`. Its docstring says that the next scan reads these names again, and why only those with 巻.
- [x] Comments: `Comic.filename_type` and `_rederive` say that an empty type also means "read the name again".
- [x] `CLAUDE.md` and `AGENTS.md`, at the end of the paragraph on search rows and sort keys: "An unchanged file's name is not read again, so a change to what `domain/filename.py` gives needs a migration that empties `comic.filename_type` for the names it may change; the next scan reads those again without opening the files."
- [x] Run `uv run pytest`, then `uv run ruff check && uv run ruff format --check` and `uv run mypy --strict src tests/memory_uow.py`. All pass.
- [x] `SUMMARY.md` entry 2. Commit: `fix(scanning): read names with a volume again after the upgrade`.

## Task 3: review and pull request

- [x] One reviewer on the most capable model, with "Review focus". Fixes go in this pull request.
- [ ] When Rick says so: push, and open the pull request to `develop` with the title above and "Closes #81". Under risks: the correction comes with the first scan after the upgrade, and names like "Robot 8 - 12巻" are still read as ranges.
- [ ] A new migration makes the daily release job wait for a person, so the release that carries this is Rick's to start.

## Entries

`TODO.md`:

```md
## [2026-12-27] Fix: A volume after a spaced dash

**Objective:**
"Kaiju No. 8 - 12巻" is volume 12 of "Kaiju No. 8", for new comics and for those already scanned (issue 81).

**Approach:**
As in `docs/superpowers/plans/2026-12-27-volume-after-dash.md`: a number that a title calls "No." does not begin a range over a spaced dash. Migration 0013 marks the names that have 巻, and the next scan reads them again.

**Tests:**
Single volumes and ranges in `tests/unit/test_filename.py`, what the migration marks, and a scan that corrects a comic and keeps its progress.

**Risks & Tradeoffs:**
"Robot 8 - 12巻" looks the same as a range, so its volume stays empty and the series is "Robot". Details change with the first scan after the upgrade, not during it.
```

`SUMMARY.md`, entry 1 (add the time):

```md
**Change Type:** Fix
**Scope:** file names

**Summary:**
A number that a title calls "No.", as in "Kaiju No. 8 - 12巻", stays in the series, and the volume after the dash is read. Ranges still give no volume.

**Rationale:**
"No." is the only sign in the name itself that tells the two apart. A 1, or a "No." with no title straight before it, may begin a range, so those stay as they were.

**Bug Fix Context (if applicable):**
Two rising numbers with a spaced dash between them were always taken for a range.

**References:**
- TODO.md: A volume after a spaced dash
- Issue: GH-81
```

`SUMMARY.md`, entry 2 (add the time):

```md
**Change Type:** Fix
**Scope:** scanning, database

**Summary:**
Migration 0013 empties `filename_type` for comics with 巻 in their path, so the next scan reads those names again without opening the files.

**Rationale:**
The scan already ranks sources, keeps edits and writes the search rows and sort keys. Working it all out in the migration would need a frozen copy of each of those rules.

**Bug Fix Context (if applicable):**
The name of an unchanged file is not read again, so the new rule alone would not reach comics already scanned.

**References:**
- TODO.md: A volume after a spaced dash
- Issue: GH-81
```

## Decided

**Titles that end in a number without "No."** ("Robot 8 - 12巻") look the same as a range ("Robot 11 - 20巻"). Rick decided on 2026-12-27: **leave them as ranges**, with no volume (option 1 of the three put to Rick). So there is never a wrong volume from them, at the price that the series loses its number, as before. Believing the folder above (`Robot 8/Robot 8 - 12巻/`) can be added later in the same way.

## Left alone

- A full-width dash stays at the end of the series: `Kaiju No. ８ － １２巻` gives "Kaiju No. ８ －" and volume 12. Every name with one has this today, as `_clean` strips only narrow dashes. It needs an issue of its own.
- `№` as one character is not read as "No.".

## For issue 82, which follows

- Its migration is 0014 or later. `migrations/versions/0013` and the two `"0013"` in `test_db.py` are where it starts from.
- If it changes only sort keys, it works them out from the stored fields, as 0012 did. Comics still marked by 0013 then get theirs from the next scan, by the newest rules, so the order does not matter.
- If it changes what a name gives (`_DIGITS` reading ".5"), those names must be marked again, as here. `_TITLE_NUMBER` and `_SETS` both use `_DIGITS`.
