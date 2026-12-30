# Keep progress when a renamed comic can't be opened: design

**Revised 2026-12-29:** gaps G1 to G8 of the audit closed. Each fix is marked, and listed at the end.

**Issue:** 96. **Status:** approved by Rick on 2026-12-29, with the recommended answers. Points marked **(call)** are the author's choices, not Rick's.

## What changes for you

You rename `a.cbz` to `b.cbz` and put another comic at `a.cbz`. Tankobox can't open `b.cbz` yet: the permissions are wrong, or it is half copied. Today, after two scans (two hours, as scans are hourly), the other comic gets your reading progress. When `b.cbz` opens, it is unread. Nothing says that this happened, and it can't be undone.

After this change the other comic starts unread, and yours shows as missing with its progress. When `b.cbz` opens, your comic is found there and has its progress again.

**The price:** Tankobox can't tell a comic that was swapped from one you replaced with a better copy. While a file that turned up or changed since is unreadable, it keeps them apart to be safe, and the better copy starts unread. That can be **many comics at once** [G2]: with 12 comics replaced and one unrelated bad download that lasted two scans, none of the 12 kept its progress in its new copy. It also holds for:

- a better copy put at the name of a comic already missing, if a file has become unreadable since that comic left;
- a **damaged** comic replaced with another edition, while another file that became unreadable or damaged in the same scan or later still is [G4];
- a comic that was gone while its library was just moved, even with nothing unreadable [G5].

**One press puts it right.** Tankobox shows which comics it kept apart, and **These are the same comics** gives each new copy its old progress (Rick's choice, 2026-12-29) [G2].

**It would be a failure if** one comic's progress went to another, or if replacing a comic stopped keeping its progress in a library where nothing new is unreadable.

**Not part of this:** with every file readable, other pages at a known name still take that comic's record, as now. That includes a comic deleted and another put at its name later. The one exception is a comic that was gone while its library was just moved [G5].

## What happens today

Tried on `develop` (9728eaa) with generated comics. "Can't be opened" was a refused permission. Each case was run with the file unreadable for 1, 2, 3 and 5 scans.

**Still wrong.** The issue says the progress stays with the old path. It is worse: except in case 9, another comic gets it.

| | Steps | Goes wrong after |
|---|---|---|
| 1 | a renamed to b, another comic at a; b can't be opened, or is half copied and stalls | 2 scans |
| 2 | As 1, but the other comic is put at a one scan later, when a is already marked missing | 1 scan more |
| 3 | A chain: a to b, b to c, a new a; b can't be opened. The comic of c is safe | 2 scans |
| 4 | a renamed over b, another comic at a; b can't be opened. **Both** comics lose their progress | 2 scans |
| 5 | As 1, and the new a is half copied. It completes before b opens | 1 scan |
| 6 | a copied to b, which can't be opened; one scan later a is replaced | at once |
| 7 | As 2, with a among 12 of 30 comics waiting to be confirmed as missing | 1 scan more |
| 8 | After "Change folder": a half-copied other comic at a completes after 2 scans; or a is confirmed as missing, and another comic is then put there | 2 scans; at once |
| 9 | b renamed to c, which can't be opened, and an older copy of b is already missing. Nobody gets the progress, but it stays with the missing b, and c is a new comic | 2 scans |
| 10 | a renamed to a name that can't be listed (not valid UTF-8), another comic at a | at once |

In case 1 it makes no difference if b is renamed again while unreadable, or turns out to hold a third comic.

**Not wrong, for up to 5 scans:** a renamed and nothing put in its place; the same, marked missing or confirmed meanwhile; a chain whose last file, or whose new first file, can't be opened; two comics that swap names, with one or both unreadable or half copied; a copy that grows between scans; case 1 right after "Change folder".

**What issue 93 changed:** only libraries whose folder has just moved. The loss found in the review of pull request 187 is fixed there for a file that can't be opened, but not for a damaged one (case 8). For all other libraries, the code from before 187 gave the same results.

**Why:** the scanner waits one scan for an unreadable file. If the file is the same at the next scan, it is forgotten, and other pages at a known name are taken for a new version of the comic there.

## How it works

### The rule

> Other pages at a comic's name take its record only if no unreadable file could be that comic.

An unreadable file **could be** a comic if one of these holds:

- It became unreadable, or last changed, in the scan in which the comic was first not in its place, or later.
- It can't be opened, and has exactly the size on record for the comic. This is for case 6 **(call)**.

A file that was unreadable while the comic was still in its place is not suspected. So one bad file that has been there for years changes nothing.

If a file could be the comic, the scanner does what it does after "Change folder": the pages at the name become a new comic, and the old record keeps its pages, progress, history and edits and leaves the name. From then on only a file with its own pages can bring it back, under the rule for moves: one file, one comic.

That covers cases 1 to 7. The others need a little more:

- **Case 8:** a comic that is not in its place while the library is marked just moved never gives its record to other pages, even once the mark is gone, until its own pages are seen.
- **Case 9:** the comic is not marked missing while a file could be it. Its library's card asks. A half-copied comic that has such a twin is treated the same way.
- **Case 10:** a name the listing had to leave out may be the comic too, whatever the reason: not valid UTF-8, or the same name as another file written with different Unicode. These names are kept in **a list of their own**, each with the scan it was first left out in [G1]. In the list of unreadable files, a left-out name that looks the same as a healthy comic's made that comic look lost: a better copy of it started unread, and after "Change folder" the library never settled. A name first left out counts as newly unreadable for one scan.

### How long it waits

One scan, as now. A new or changed unreadable file still puts off what it may be part of. A file that keeps changing puts it off again each time. At the first scan where nothing unreadable is new, the scanner decides by the rule.

The suspicion ends when the file opens or is gone, or when the comic is found. The comic can be found again at any time after that.

## What people see

| When | Library | Scan's list of problems |
|---|---|---|
| First scan | The comic is still at a. Opening it says "This comic's file has changed." | b, with the reason. a: "It looks like a comic that could not be read just now. It will be looked at again on the next scan." |
| Second scan | a is a new, unread comic. The old one is under **Missing comics**, with its progress | b, with the reason. a, with one new line (below) **(call)** |
| b opens | The old comic is at b, with its progress. It is no longer missing | Nothing |

The new line, shown in the scan that decided it, and not again: "Another comic was here before, and may be in a file that can't be read. It keeps its reading progress and shows as missing until it is found."

What the person can do: make b readable (the reason says what is wrong), then **Scan now**. If the comic really was replaced, press **These are the same comics**.

The present question still comes when 10 or more comics, and more than 20% of the library, are gone. In case 9 the card says "1 comic is no longer in its folder." with **Mark as missing** and **Check again**. If they press **Mark as missing**, there are two missing comics with the same pages. The scanner won't choose between them, so c is a new comic when it opens and the progress stays with b.

### These are the same comics [G2]

While a library has comics that were kept apart, its card has one more line **(call)**: "12 comics may be new copies of ones that are gone." with **Look at them…**. It comes before the question about comics that are no longer in the folder, as the same comics can be in both, and joining takes them out of that one. That opens a window:

```
Are these the same comics?
Another file took the place of each of these, and Tankobox could not tell if it is the same comic.
Untick any that you renamed or moved.

[x] Vol. 1    was read
[x] Vol. 2    was on page 40 of 180
[ ] Vol. 3    not read

[These are the same comics]   [They are different]   [Close]
```

- All are ticked at first, except where the new copy has been read already. At most 500 are shown at a time, then the next.
- **These are the same comics:** the old record takes the new file, just as when a comic is replaced with every file readable. It keeps its id, progress, history and edits. The new copy's record goes. If the new copy was read meanwhile, both histories are kept, and the place read last counts.
- **They are different:** both stay as they are, and Tankobox stops asking about them.
- The page of such a comic has the same two buttons, for that comic alone.
- It can't be undone, and the window says so. If the unreadable file later turns out to be the old comic, it is then a new, unread one.

The line goes by itself when the old comic is found, or either of the two is removed.

## What changes in the code

- **Database,** one migration with the next free number, columns only:
  - `library.scans`: how many scans have finished. A count, as a clock can be set back.
  - `comic.left_scan`: the scan in which the comic was first not in its place. Empty when it is there. Two values have names [G7]: `LEFT_UNKNOWN` (0), so any unreadable file could be it, and `LEFT_DURING_MOVE` (-1), so it never gives its record away.
  - `library.unread_files`: each entry also gets the scan in which the file was first seen as it is. In the code it is a small class with named fields, not a list of three numbers [G7].
  - `library.left_out_names`: names the listing left out, each with the scan it was first left out in [G1].
  - `comic.kept_apart_id`: for a new comic, the id of the record it was kept apart from [G2]. Ids are never used again, so it can't come to mean another comic.
- **The upgrade** empties `unread_files`, so every unreadable file counts as new in the next scan. Comics that are missing **or damaged** at that time get `LEFT_UNKNOWN` [G4], so any unreadable file could be them **(call)**: the safe side, as nobody knows when they left. In a library with an old bad file, a better copy put at such a comic's name starts unread. No file is read again. Progress already given to another comic can't be brought back, and comics kept apart by 0.2.0 after "Change folder" are not offered for joining.
- **`domain/scan_plan.py`:** the rule itself, as one plain function with no disk or database: when the comic left, its size, and the unreadable files and left-out names, in; whether one could be it, out [G7].
- **`application/scanning.py`:** the rule asked in `_apply_moves` and `_prepare`, `_still_wanted`, and what is written at the end. A comic removed by hand during the scan must be skipped there. **The new lines are collected and written after the last transaction [G3]:** each needs a write of its own, and inside that transaction it would wait for ever for the lock the scan itself holds. If the scan is stopped in between, only the line is lost; the card still shows the comics.
- **`application/ports/scanning.py`, `infrastructure/scan_repository.py`, `tables.py`:** the new values, written in the last transaction with one statement for all comics.
- **Joining [G2]:** `application/same_comics.py`, using the code that stores a replaced comic, and `catalog.reindex`.
  - `GET /api/libraries/{id}/kept-apart`: the pairs, at most 500, and how many there are. 404.
  - `POST /api/libraries/{id}/kept-apart`: up to 500 pairs of ids, and `same` or `different`. 200 with how many were changed and how many no longer applied. 404, 422, and 409 `scan_running` while a scan of that library runs, as it works from what it loaded at its start. That is looked at in the same transaction as the change.
  - Each pair is checked again: `kept_apart_id` still names the old record, the new comic is present, and the old one is not in its place. The old one also leaves the list of comics waiting to be confirmed.
- **Documents:** `CLAUDE.md` with `AGENTS.md`, "Following moved files" in `ARCHITECTURE.md`, the main design's part on scanning, and "Scanning" in the user guide.

## Approaches

| | For | Against |
|---|---|---|
| **A. Keep the comics apart, and remember when each left (recommended)** | Fixes all ten cases. The new comic can be read after one more scan. Old bad files change nothing | A migration. Real replacements can start unread, as under "The price", until a button is pressed |
| B. The same, but compare only sizes | No migration | Misses half-copied files (1, 5, 8), and files a tagging program renamed and wrote to |
| C. Wait until the file can be opened | A real replacement always keeps its progress | A file that never opens blocks the name for good: the comic there can't be read |
| D. Always keep them apart, as after "Change folder" | The simplest rule, with no memory | Every better copy starts unread, in every library |
| E. Leave it | Nothing to build | Progress goes to another comic, without a word |

## Tests

- **In `test_scanning.py`,** for a file that can't be opened and one half copied, over 1, 2, 3 and 5 scans:
  - `test_another_comic_at_the_old_name_never_takes_the_progress`: cases 1 to 5 and 7, one parameter each
  - `test_a_copy_that_cannot_be_opened_is_told_by_its_size`
  - `test_a_comic_that_left_during_a_folder_change_never_gives_its_record_away`
  - `test_a_comic_with_a_missing_twin_is_asked_about_not_marked`
  - `test_a_name_that_cannot_be_listed_may_be_the_comic`
  - `test_a_name_left_out_never_makes_a_healthy_comic_look_lost`, also after a folder change [G1]
  - `test_the_new_line_is_written_after_the_last_transaction` [G3]
  - `test_a_batch_beside_one_bad_file_is_kept_apart_and_can_be_joined` [G2]
  - `test_a_damaged_comic_beside_another_is_kept_apart_when_replaced` [G4]
  - `test_a_comic_gone_during_a_folder_change_can_be_joined_later` [G5]
- **The rule by itself,** in `tests/unit`: each named value, the scan before, the same and after, and the size [G7].
- **Joining:** progress, history, edits, search and id before and after; a new copy already read; a pair that no longer applies; while a scan runs; 500 pairs at once. In the browser, by keyboard, with no accessibility faults.
- **What must not change:** `test_a_replaced_comic_keeps_its_progress_beside_an_old_bad_file`, and the cases listed above as not wrong.
- **The upgrade:** a database of revision 0015 with an unreadable file, a missing comic and a damaged one.
- **Random scans** (`test_scan_fuzz.py`): a fault may last 2 to 3 scans on any file. The rule that forbids this today (`may_stay_faulty`) is why they never found the bug. 5,000 trials before merging. What puts the database back between trials must also empty the new columns.
- **The write lock [G6]:** the present test of it gets a case with an unreadable file. Before merging, it is measured in the container with 20,000 replaced comics, against `develop`. More than a tenth slower must be put right first.

**Building it:** two pull requests, released together **(call)**:

1. "fix(scan): keep reading progress when a renamed comic can't be opened": the migration, the rule and the random scans. It already notes which comics were kept apart.
2. "feat(library): join a comic with its new copy": the card, the window and the routes.

## With the other two designs [G8]

- **#106 (backup and restore).** Its first pull request, the backup before an upgrade, is merged before this, as this has a migration. They are built at the same time. The new values only mean something together, so a backup must hold the whole database, and it does. A restore marks every library as just moved, so comics then gone never give their record away by themselves. That makes the button matter more. A restore must also empty `left_out_names`, as it does `unread_files`.
- **#98 (read PNG pages in full)** is built at the same time and merged after this. It keeps the old fingerprint beside the new one and compares by it, also for missing comics, so its upgrade makes no comic look replaced. "Other pages" in the rule here then goes by its test.

## Decisions for Rick

All four were decided by Rick on 2026-12-29, as recommended.

1. **Other pages at a comic's name, and an unreadable file that could be the comic.**
   - Keep them apart, A (recommended). For: fixes all ten cases, and the button repairs a wrong guess. Against: the price above, a migration, and a button to build.
   - Compare sizes only, B. For: no migration. Against: half-copied and rewritten files still lose progress.
   - Wait, C. For: a real replacement keeps its progress. Against: the comic at that name may never be readable.
2. **How long to wait before keeping them apart.**
   - One scan, as now (recommended). For: the new comic can be read after an hour. Against: a slow problem makes an entry show as missing for a while.
   - Three scans. For: fewer such entries. Against: three hours in which opening the comic says that its file has changed.
3. **A comic with an older missing copy (case 9).**
   - Ask on the library's card (recommended). For: the progress follows the comic if the file opens. Against: a question about a single comic, which today comes only after "Change folder".
   - Mark it missing, as now. For: no question. Against: its progress stays with the missing entry.
4. **A comic that Tankobox never could open, but that was marked as read by hand.** Renamed, with another comic put at its name, it gives the mark to that comic, in one scan. It has no fingerprint, so nothing can follow it.
   - Leave it, and say so in `ARCHITECTURE.md` (recommended). For: such a file is most often a copy that completes, and then the mark is right. Against: a mark can go to the wrong comic.
   - Keep them apart here too. For: the same rule everywhere. Against: a copy that completes beside another unreadable file would lose its mark for good.

## How each way to lose progress is stopped

| Way | What stops it |
|---|---|
| Other pages at the name take the record | The rule, asked in `_apply_moves` for each such name that no comic moved to |
| The record is overwritten before the last step | `_sort` writes at once only for the same fingerprint, or for a record never read |
| A file at the name later takes it | A record kept apart is under a path no file can have (`_no_file`). One still at its name is asked about again, by `left_scan` |
| Another comic's file is matched to it | `match_moves`: the same pages, one file and one comic, or no match |
| The scan stops half way | `left_scan`, `scans` and `unread_files` are written with the moves, in one transaction, or not at all |

**What is left, by choice:**

- A reader still open on the new copy when it is joined finds it gone, and a page turned just then is not saved.
- Decision 4.
- A copy of a that stalls half way, and a scan later a is replaced (case 6, but half copied): its size says nothing.
- The unreadable file is deleted, or opens as something else, after one scan only. Then nothing unreadable is left, and today's rule for replaced files applies.
- Nothing is unreadable, but a's pages are now in two new files. Copies are not guessed at, so other pages at a take the record, as today.

## What was run, and what was not

- On `develop`: 33 sequences of steps over 1, 2, 3 and 5 scans, and case 10 and decision 4 once each. The code from before pull request 187: 26 of them. All are outside the repository.
- The usual random scans, 700 trials: all pass on `develop`. With faults that may last on any file, 92 of 291 trials failed, and in 91 progress went to another comic.
- Rule A on a copy of the code: none of the ten cases went wrong. No failure in about 900 random trials with lasting faults, or in 400 of the usual ones. All of `test_scanning.py` passed but one test, which puts an older database back by hand and must also drop the new columns. With rule B, 54 of 206 random trials gave progress away.
- 3,000 replaced comics beside one unreadable file held the write lock for 0.3 to 0.4 s, against 0.27 s today, on a Mac.
- After the audit, on 2026-12-29, on a copy with left-out names in their own list and the new lines written afterwards: the ten cases gave the same results, 845 random trials with lasting faults had no failure, and `test_scanning.py` passed but for the same one test. With 20,000 replaced comics beside one unreadable file, the longest write took 2.0 s on a Mac, against a limit of 5 s. A slow NAS could come close to that, but today's code is only a little faster (0.27 s against 0.31 s at 3,000).
- **Not checked:** joining, which is new here and was not tried; the named values, as the trial used 0 for both; a network share, Linux, real files with wrong permissions (the refusal was simulated), the upgrade of a database with data in it, the web app in a browser, and the new line's wording with a reader.

## Revision changelog

| Gap | Summary | Where closed |
|---|---|---|
| G1 | Left-out names have a list of their own | The rule, case 10; What changes in the code |
| G2 | The price for a whole batch, and a button that joins comics | What changes for you; These are the same comics; What changes in the code |
| G3 | The new lines are written after the last transaction | What changes in the code |
| G4 | Damaged comics pay the same price, also after the upgrade | What changes for you; What changes in the code |
| G5 | Comics gone during a folder change stay apart, and can be joined | What changes for you |
| G6 | 20,000 comics measured, and a limit before merging | Tests; What was run |
| G7 | The rule is a plain function, with named values | What changes in the code |
| G8 | The notes on #98 and #106 are up to date | With the other two designs |
