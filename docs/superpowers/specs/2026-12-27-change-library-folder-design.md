# Change a library's folder: design

**Issue:** 93. **Status:** approved by Rick, 2026-12-27. Points marked **(call)** are the author's choices, not Rick's.

## Why

A library is tied to its folder. Rename the folder, or move it to another drive, and the library goes offline. Adding it again starts every comic as unread. The only way back is the old name.

**Goal:** point the library at the folder's new place and keep the reading progress, history and edits of every comic.

**It would be a failure if** a wrong folder lost progress, gave one comic's progress to another, or marked comics missing without asking.

**Not part of this:**

- Bringing progress back after a library was removed. That would be a story of its own.
- Moving a library to or from cloud storage.
- Moving, renaming or changing any comic file.

## What people see

"Change folder" is in the library's Edit window. An offline library also has a link, "Has its folder moved?". Both open the folder picker that adding a library uses, then this:

```
Change folder of "Manga"
Now:  /libraries/manga      New:  /libraries/new-drive/manga

118 of 120 comics found here.
2 not found: they keep their progress and show as missing.
5 files here are new and will be added.

[Look inside the files]   [Cancel]   [Use this folder]
```

| What the check finds | What is offered |
|---|---|
| Every comic | Use this folder |
| Some comics | Look inside the files, or use this folder anyway |
| No comics | Look inside the files. The folder can't be used yet |
| No comics, after looking inside too | The folder is refused, with the reason |
| The library has no comics yet | Use this folder: there is nothing to lose **(call)** |

Nothing changes before "Use this folder". To go back, change the folder again.

## How it works

### The quick check

It lists the new folder as a scan does, and opens no file. A comic is **found** if a file with the same path inside the folder has the same size. The modified time is not compared, as copying to another drive often changes it **(call)**.

"120 comics" are those that are not already missing. One that is missing already and turns up in the new folder is picked up by the scan, as today.

The folder is refused, as when adding a library, if it is outside `/libraries`, hidden, unreadable, or overlaps **another** library. It may be inside the library's own old folder, or hold it. Choosing the present folder is refused, as there is nothing to change.

### Looking inside the files

A background job in the long lane, so that scans and covers go on. It reads only the files that the quick check could not match, and matches them by fingerprint under the scanner's own rule: one file and one comic with the same pages. Copies are not guessed at.

The window can be closed meanwhile. The result is kept with the library, and shown when "Change folder" is opened again.

A comic that has never been read has no fingerprint, so only the quick check can find it.

### The switch

One transaction:

1. The overlap is checked again.
2. The library's jobs are cancelled. A scan of the old folder that is still running can't write after this, as it looks for that at the start of each write.
3. The folder changes, the comics shown as not found are recorded as confirmed, and the library is marked **just moved**.
4. A scan is queued.

The switch names the check it is based on. If that check has been replaced by a newer one, or the library's comics have changed since, it is refused and the new numbers are shown.

### The scan after it

Two rules hold while a library is marked just moved. Without them, today's scanner would break the promises above.

- **A different comic at a known path is a new comic.** Today the record at that path takes the new content, and so the progress of the old comic. Here the old one keeps its progress and is treated as gone, unless it is found elsewhere.
- **Anything gone that was not confirmed is asked about, however few.** Today the question comes only for 10 comics or more, and more than 20% of the library. A library of nine could otherwise be marked missing with no question.

The mark is cleared by the first finished scan that leaves no comic waiting for an answer, no file that it could not read for the first time, and no file it could not read that differs from the record at its path: a file that has never been read keeps the protection, as a record taking its pages would give the comic's progress to another file, and what depends on such a file is decided by the scan after. An offline or stopped scan does not clear it. While the mark is there, a file replaced by one with other pages is a new comic too **(call)**.

Files whose modified time has changed are read again by that scan. After a copy to another drive that can be all of them. Comics can be read meanwhile.

## What changes in the code

- **Database:** two migrations, with the next free numbers, made after issue 81's: the "just moved" mark of a library, and a table for the newest check of each library.
- **`domain/scan_plan.py`, `application/scanning.py`:** the two rules above.
- **`application/libraries.py` and its ports:** the check and the switch. The application reaches files only through `LibraryFolders` and `Storage`, as now.
- **`worker/main.py`:** the job that looks inside the files.
- **API:** new routes to start a check, read its result, look inside the files, and switch. `PATCH /api/libraries/{id}` still refuses a path, so that the check can't be skipped.
- **Web app:** `LibraryCard.tsx`, a new window that uses `FolderPicker`, `strings.ts`, and the generated API types.
- **Documents:** "Keep a library folder's name" in the user guide, the README's roadmap, the main design (sections on libraries and scanning), and `CLAUDE.md` with `AGENTS.md` for the two scan rules.

## Approaches

| | For | Against |
|---|---|---|
| **Quick check first, reading files only if needed (Rick's choice, 2026-12-27)** | Fast after a rename or a move. Comics keep their own records | Two kinds of check, and two new rules in the scanner |
| Always read every file | One check, and the most certain | A full read each time, even when only the folder's name changed |
| A second library, then carry the progress over | The old library is untouched until the end | A full first scan, everything listed twice, and progress, history and edits to be moved between records |

**Decided by Rick, 2026-12-27:** a poor match is shown and the person decides, with the slower check offered; a folder where nothing matches is refused after it.

## Tests

- **The rules, with no disk:** a different comic at a known path; one, nine and ten comics gone; some of them confirmed; the mark kept and cleared.
- **With real folders:** renamed; copied with new times; rearranged inside; half copied; empty; the wrong folder with the same file names, such as `c001.cbz`; two copies of one comic; a library that is offline. After each, progress, history, edits and comic ids are compared with those before.
- **At the same time:** a switch while a scan of the old folder is writing; a check replaced by a newer one; two switches at once.
- **Random scans** (`test_scan_fuzz.py`) gain a change of folder, and are run with many more trials than usual.
- **In the browser:** change the folder of an offline library, and refuse a wrong one, with keyboard only and with no accessibility faults.
- **Time:** the quick check with 20,000 comics.

## Building it

Three small pull requests to `develop`, each usable by itself **(call)**:

1. The migration, the mark and the two scan rules. Nobody notices a change.
2. The quick check, the switch and the window. A folder where nothing matches is refused.
3. Looking inside the files.

## Risks

- **The scanner's rules are easy to break,** and a mistake gives one comic's progress to another. Hence the first pull request by itself, with the random scans.
- **The quick check is made while the person waits.** It is a listing only, but has not been timed on a NAS. If it is slow there, it becomes a background job like the other one.
- **Same path, same size, different comic:** the quick check counts it as found. The first rule still keeps the old comic's progress if the scan reads the file. If the modified time is the same too, the file is not read and is taken for the same comic, as in any scan today.
