# TODO

## [2026-12-29] Docs: Plan for reading PNG pages in full

**Objective:**
Say task by task how issue #98 is built, so that it can be built without asking anything.

**Approach:**
Twelve tasks in two pull requests: first one rule for comparing comics, with no change that anyone notices, then the second fingerprint, the reading in full and the look into comics already scanned. Built after #96.

**Tests:**
No code changes. A prototype passed 460 random trials, and the fixed values of the recipe were worked out twice.

**Risks & Tradeoffs:**
The plan was written before #96 is built, so its first task compares it with that code. The browser test, the upgrade in a container and the time of page 1 were not tried. The plan has a step for each.

## [2026-12-29] Docs: Design for reading PNG pages in full

**Objective:**
Write down how a comic with PNG pages gets a stronger fingerprint without losing progress in comics already scanned, for issue #98. Rick approved it on 2026-12-29.

**Approach:**
One design document. It was audited for gaps before approval, and all 12 are closed in it. It is built after the backup before an upgrade (#106) and after #96, in two pull requests.

**Tests:**
No code changes. A prototype outside the repository went through the random scans, last with the rule that looks at the whole library: 540 trials, none failed.

**Risks & Tradeoffs:**
A large library of PNG comics on a slow disk takes hours to read once, in turns of 10 minutes. Not tried on a NAS.

## [2026-12-29] Docs: Plan for keeping progress when a renamed comic can't be opened

**Objective:**
Say task by task how issue #96 is built, so that it can be built without asking anything.

**Approach:**
Twelve tasks in two pull requests: the rule, then the button that joins a comic with its new copy. Both are released together, after the backup before an upgrade (#106).

**Tests:**
No code changes. The rule, the upgrade and the joining were tried on a copy of the code outside the repository: 863 random trials with lasting faults had no failure.

**Risks & Tradeoffs:**
The routes, the web app and the container were not tried. The plan has a step for each.

## [2026-12-29] Docs: Design for keeping progress when a renamed comic can't be opened

**Objective:**
Write down how a comic keeps its reading progress when it is renamed, can't be opened for a while, and another comic takes its name, for issue #96. Rick approved it on 2026-12-29.

**Approach:**
One design document. It was audited for gaps before approval, and all 8 are closed in it. It is built after the backup before an upgrade (#106), in two pull requests: the rule, then the button that joins a comic with its new copy.

**Tests:**
No code changes. The rule was tried on a copy of the code: none of the ten cases went wrong, and 845 random trials with lasting faults had no failure.

**Risks & Tradeoffs:**
Better copies can start unread while an unrelated file is unreadable. **These are the same comics** gives them their progress back. That button has not been tried yet.

## [2026-12-29] Docs: Clearer steps for installing

**Objective:**
Let someone who installs Tankobox for the first time get through the README without guessing, also when Docker runs on a server or NAS. It follows a review of the README from that person's view.

**Approach:**
Say near the top what is needed, with a link to the steps. Ask first where Tankobox will run, and give an SSH tunnel for reaching the setup page of a server. Say on which machine and as whom to run `id`, what the `config` folder is, and what a mounted folder is called in the app. Not taken from the review: the whole Compose file in the README, and the steps twice, as second copies go out of date.

**Tests:**
Set up an account through such a tunnel to a throwaway container. Check the links, and run the tests that read the README.

**Risks & Tradeoffs:**
The tunnel was tried with a container as the server, not with a NAS. Some of those have SSH or its port forwarding turned off.

## [2026-12-29] Docs: Plans for daily backups, their page and restoring

**Objective:**
Say task by task how parts 2 to 4 of issue #106 are built, so that they can be built without asking anything.

**Approach:**
Three plans, one for each pull request: daily backups and their page (6 tasks), restoring at start and by command (7 tasks), restoring from the page (4 tasks). They are built after #96 and #98.

**Tests:**
No code changes. A prototype restore was ended at 13 or 14 points, on macOS and in a container with the image's SQLite, and always came to the same database.

**Risks & Tradeoffs:**
The plans' own code and tests were not run, nor were the Compose commands, Firefox, WebKit, a NAS or a real power cut. The plans have steps for all but the last two.

## [2026-12-29] Docs: Plan for the backup before an upgrade

**Objective:**
Say task by task how the first of the four parts of issue #106 is built: a checked copy of the database before a new version changes it. Nothing is built before Rick approves the plan.

**Approach:**
Six tasks: the rules, the copy, the start of the server, the container, the documents, and the checks before the pull request. No page, route, migration or dependency.

**Tests:**
No code changes. What the plan rests on was tried with the image's own SQLite, also on a shared folder of Docker Desktop.

**Risks & Tradeoffs:**
Tankobox will not start after an update if there is no room for the backup. That was decided in the design: the log says why, and the old version still works.

## [2026-12-29] Docs: Design for database backups and restore

**Objective:**
Write down how Tankobox backs up its database before an upgrade, daily and on demand, and how a backup is restored, for issue #106. Rick approved it on 2026-12-29.

**Approach:**
One design document. It was audited for gaps before approval, and all 15 are closed in it. Building follows in four pull requests; the first, the backup before an upgrade, gets its own plan and can be released early.

**Tests:**
No code changes. The parts most likely to damage a database were tried with a prototype outside the repository: a restore ended dead after each of 11 points came to the same database each time.

**Risks & Tradeoffs:**
Not tried on a NAS, a slow disk or the image's own SQLite. The routes and the page are on paper only.

## [2026-12-29] Chore: A folder for scratch files

**Objective:**
Have one place in the repository for temporary files that must never be committed.

**Approach:**
Ignore `/.scratch/` in `.gitignore`. The folder itself is made on each computer, as git does not keep an ignored one.

**Tests:**
`git check-ignore` names the rule for a file in it.

**Risks & Tradeoffs:**
None known. The image does not get it either, as `.dockerignore` leaves out what it does not name.

## [2026-12-29] Chore: Security fix in a package of the lint tool

**Objective:**
Take the fix for GHSA-p9q2-3w37-w9wr in `minimatch`. The notice came out on 2026-12-30 (UTC), and since then `pnpm audit` fails on every pull request.

**Approach:**
Update `minimatch` to 11.0.25 in the lock file. It and one package it needs are less than a week old, so both exact versions are let through, as `CONTRIBUTING.md` says for security fixes.

**Tests:**
`pnpm audit`, lint, types and the web tests.

**Risks & Tradeoffs:**
Two versions are used before they are a week old. Both are by the author of `minimatch`, run no install script, and are used only while developing. Take the two exceptions out from 2 January 2027.

## [2026-12-29] Fix: Web updates that merge by themselves

**Objective:**
Let minor and patch updates of the web app merge by themselves. Each one waits for a person with "it was not made for `develop`", as pull request 195 did.

**Approach:**
`.github/scripts/rate_update.py` took the third part of the branch name as the target branch. Dependabot puts the directory before it, unless that is `/`, so for the web app the third part is `web`. Check instead how the name begins, against the four beginnings that are made for `develop`. The workflow runs the script of the default branch, so the fix works only once it has reached `main`.

**Tests:**
A web group update as in pull request 195 merges. Branches not made for `develop` wait, also when `develop` is elsewhere in the name. A small update on the branch of every entry of `.github/dependabot.yml` is not refused.

**Risks & Tradeoffs:**
A new directory or ecosystem in `.github/dependabot.yml` must be added to the script too. Until then its updates wait, and a test fails.

## [2026-12-29] Docs: Correct documents that no longer match

**Objective:**
Make the project documents match what was built and released, for issue #80: the design spec's spike 2 status and open base choice, the status and order of work in `CLAUDE.md` and `AGENTS.md`, and the Part B entry below.

**Approach:**
Edit only the text that was wrong: spec sections 10 and 14; the Status, Repository and Order of work sections of `CLAUDE.md` and `AGENTS.md` (identical from the first `## `); and the Part B entry here. The Order of work now follows the GitHub issues and the "Stage" field of project 6, and the push rule Rick set on 2026-12-29. The four points from the reviews of pull requests 1 and 5, and the docstring of `open_comic`, turned out to be corrected already, so they needed no change.

**Tests:**
`tests/unit/test_agents_file.py` checks that `CLAUDE.md` and `AGENTS.md` still give the same instructions. No code changes, so no other tests. Read the changed documents for file names and links that exist.

**Risks & Tradeoffs:**
The new push rule makes branches public without a separate check: once Rick asks for a task, its branch and pull requests go to the public repository. Keep commits small and check them before pushing. A force push still needs asking each time.

## [2026-12-29] Feature: Shorter waits for CI on a branch

**Objective:**
Cut the wait for a pull request's checks from about 18 minutes to about 6, with the same tests.

**Approach:**
Two pull requests. First, a newer push cancels the older run of its pull request. Then each browser and the timings with 20,000 comics get a job of their own, beside the container test.

**Tests:**
Check the concurrency group, with its fallback for pushes. Check that every browser of the Playwright configuration and the timings have a job, and that the new jobs obey the documentation rule. Check the workflow with actionlint.

**Risks & Tradeoffs:**
A replaced commit gets no full result. Each new job builds the image again, from the cache. The new jobs protect a merge only once the rulesets require them.

## [2026-12-29] Feature: Skip container work for documentation changes

**Objective:**
Save both image builds and the browser tests when only documentation changes.

**Approach:**
Keep both required matrix checks. Compare the checked-out commit with the PR base only for pull requests targeting `develop`. Always test pushes, other targets, releases and hotfixes. Keep a non-editable Python package build for README changes.

**Tests:**
Exercise the workflow step in temporary Git repositories with documentation, mixed changes, renames, a linked README, different targets and unavailable history. Verify that later steps honor the decision and check the workflow with actionlint.

**Risks & Tradeoffs:**
Only known documentation paths qualify. Empty or incomplete comparisons and a linked README run the full checks. Testing every push costs more but keeps earlier failures visible (PR #190).

## [2026-12-29] Feature: Documentation and maintenance branches

**Objective:**
Allow `docs/` and `chore/` branches for pull requests into `develop`.

**Approach:**
Extend the existing short-name rule, its error message and the contributor and agent guides.

**Tests:**
Run the CI branch checker through its existing command-line tests. Check both prefixes, malformed names and rejection on `main`.

**Risks & Tradeoffs:**
Keep the release and hotfix restrictions on `main`. PR titles continue to determine version bumps.

## [2026-12-27] Feature: Change a library's folder

**Objective:**
A library whose folder was renamed or moved keeps its reading progress (issue 93).

**Approach:**
As in `docs/superpowers/specs/2026-12-27-change-library-folder-design.md` and the plan of the same date, in three pull requests: the scanner's rules, the quick check and the switch, looking inside the files.

**Tests:**
Each way of moving a folder, a wrong folder with the same file names, small libraries, a scan of the old folder still running, random scans with moves, and a browser test with the keyboard only.

**Risks & Tradeoffs:**
A mistake in the scanner gives one comic's progress to another. The quick check has not been timed on a NAS.

## [2026-12-27] Feature: Search timed in a real browser

**Objective:**
Know that search meets the design's 500 ms with 20,000 comics where people see it, not only on the server (issue 87).

**Approach:**
As in `docs/superpowers/plans/2026-12-27-search-timing.md`. The `@scale` test also times a common word, a rare one and Japanese text, from the last key press, the box's pause of 250 ms included.

**Tests:**
`tests/e2e/scale.spec.ts`, seen to fail with a slower search, an earlier word's results, wrong results and no Japanese comics.

**Risks & Tradeoffs:**
Half of the 500 ms is the pause. Covers are not timed. The comics have little metadata, and composing Japanese is tested only in `SearchBox.test.tsx`.

## [2026-12-27] Fix: A volume after a spaced dash

**Objective:**
"Kaiju No. 8 - 12巻" is volume 12 of "Kaiju No. 8", for new comics and for those already scanned (issue 81).

**Approach:**
As in `docs/superpowers/plans/2026-12-27-volume-after-dash.md`: a number that a title calls "No." does not begin a range over a spaced dash. Migration 0013 marks the names that have 巻, and the next scan reads them again.

**Tests:**
Single volumes and ranges in `tests/unit/test_filename.py`, what the migration marks, and a scan that corrects a comic and keeps its progress.

**Risks & Tradeoffs:**
"Robot 8 - 12巻" looks the same as a range, so its volume stays empty and the series is "Robot". Details change with the first scan after the upgrade, not during it.

## [2026-12-27] Fix: The volume and number under a cover

**Objective:**
Issues of a series with a long name can be told apart in the covers view (issue 76).

**Approach:**
As in `docs/superpowers/plans/2026-12-27-cover-names.md`: the list's `Name`, shared. In a title the numbers take their own line when they don't fit; in the line under it the name gives way.

**Tests:**
Unit tests for the parts, the hover text and the spoken name. Browser tests in three engines, at phone and desktop widths, with very long names and numbers, a status and a missing file.

**Risks & Tradeoffs:**
Cells keep their height, so under a title of its own a year and a four-digit number can still be cut in a narrow cell with a wide font.

## [2026-12-27] Fix: What a killed or misconfigured container leaves in `/config`

**Objective:**
Half-written covers don't stay for good, and a folder with the wrong owner is explained (issue 84).

**Approach:**
As in `docs/superpowers/plans/2026-12-27-config-leftovers.md`: the worker clears half-written covers before its lanes start, each process names the folders it can't write to, and the page cache follows no link when it cleans up.

**Tests:**
A process killed while saving a cover, links in every place a clean-up looks, folders closed to us, and the container started with `--user` on another user's `/config`.

**Risks & Tradeoffs:**
It relies on only the worker writing covers. A folder with the wrong owner is reported and not repaired, as that needs root.

## [2026-12-27] Fix: One version of Node

**Objective:**
CI and the web app's settings use the Node that builds the image, 24.24.0.

**Approach:**
Raise it in the places Dependabot does not change (`web/.node-version`, `web/package.json`, `CONTRIBUTING.md`), and test that they agree with the `Dockerfile`.

**Tests:**
`tests/unit/test_node_version.py`, one test for each place. CI's web and browser checks then run on 24.24.0.

**Risks & Tradeoffs:**
An update of Node from Dependabot now fails `pytest` until a person raises the other places in it.

## [2026-12-27] Fix: TypeScript 7 beside the tools that need 6

**Objective:**
Take TypeScript 7 (pull request 176) without breaking `lint` and `check:api`.

**Approach:**
Two names in `web/package.json`: `@typescript/native` is 7 and gives `tsc`, `typescript` is the compatibility package with the API of 6.0. Still to do: go back to one `typescript` when `typescript-eslint` (its issue 10940) and `openapi-typescript` work with 7.

**Tests:**
Every web check of CI. A planted type error, a floating promise and a changed `api-types.ts` are each still caught. The built web app is the same as with 5.9.3.

**Risks & Tradeoffs:**
Dependabot does not update packages under another name, so both are raised by hand. `openapi-typescript` asks for 5.x, so pnpm warns about 6.0; what it writes is the same.

## [2026-12-27] Feature: `main` as the default branch

**Status, 2026-12-27:**
Done: `main` is the default, and the `automation` environment accepts only `main`. Still to see for the first time: a security fix moved to `develop`, and a release prepared through the API.

**Objective:**
Set up like `task-tracker`: `main` is the default, and Dependabot's version updates still go to `develop`.

**Approach:**
As in `docs/superpowers/specs/2026-12-27-main-default-branch-design.md`, approved 2026-12-27, and `docs/superpowers/plans/2026-12-27-main-default-branch.md`.

**Tests:**
The workflows' tests: which job holds which key, the runs for pull requests to `main`, and that the release branch is made without a checkout. Then the first real update and daily run.

**Risks & Tradeoffs:**
Security fixes open against `main`, are moved to `develop` and wait for a person.

## [2026-12-25] Feature: Dependency updates that merge by themselves

**Objective:**
Minor and patch updates from Dependabot merge into `develop` once CI passes, `main` follows, and a release goes out when people would notice. Major ones wait for Rick.

**Approach:**
As in `docs/superpowers/plans/2026-12-25-dependency-updates.md`: Dependabot's settings, a script that rates each update, a daily script that decides on a release, and a GitHub App that merges.

**Status, 2026-12-26:**
Set up and switched on. `exclude-newer-package` was removed from `pyproject.toml` on 2026-12-29. Still open: see each part work for the first time.

**Tests:**
Each rule of both scripts, the settings, and that a job with the App's key uses no action that merges by itself. Then the first real updates, watched to the end.

**Risks & Tradeoffs:**
A bad version that is a week old and passes every test is published with nobody looking. Uninstalling the App stops it all.

## [2026-12-22] Feature: Part A spikes

**Objective:**
Prove the risky parts of Tankobox before building it (plan Tasks 1-4).

**Approach:**
Throwaway code on `spike/<name>` branches that are never merged. Only the findings in `docs/spikes/` are committed to `develop`.

- Task 1, repository and cover-grid spike: done, passed and approved 2026-12-22 (`docs/spikes/cover-grid.md`: overscan 4, 300x450 thumbnails)
- Task 2, ComicTagger spike: done with 12 comics from 4 series runs, not 30 (`docs/spikes/comictagger.md`). It recommends our own small Comic Vine client; Rick decides when plan 5 is written. Manga and harder matches stay unproven
- Task 3, KCC and CBR spike: done and approved 2026-12-22 (`docs/spikes/kcc-and-cbr.md`: `unar` usable; KCC needs PySide6 added and `bsdtar` or a pre-unpacked CBZ for CBR)
- Task 4, cloud reading spike: done and approved 2026-12-22 (`docs/spikes/cloud-reading.md`: range reads work; first scan about 3 to 4 hours; Google sign-in needs a pasted address or its own redirect handling)

**Tests:**
None. Spikes are throwaway; each one ends with measured results in its findings document.

**Risks & Tradeoffs:**
Measurements on one development machine don't show how a slower server or client behaves. Task 4 needs the account owner to sign in.

## [2026-12-22] Feature: Part B first usable version

**Objective:**
A Docker web app that scans comic and manga libraries, lets you browse and search them, and reads them (plan Tasks 5-18).

**Approach:**
Test-first, following the plan, on `feature/libraries-and-reader`, which has since been merged. Approved 2026-12-22 after the Part A checkpoint, with the plan changes recorded in the plan.

Tasks 5 to 18 are done. For step 4 of Task 18, Rick tried 0.1.0 and approved it.

All of the items left for later are settled: the image is published on GHCR, covers of comics that are gone are cleared after each scan, the browser tests run in CI, and the licence is AGPL-3.0-only. The trials on a Linux host or NAS, with a real manga collection and behind a reverse proxy were closed as not planned (issues #88 to #90).

**Tests:**
As listed in each plan task, with at least 80% coverage on changed code.

**Risks & Tradeoffs:**
Don't mount host folders that overlap (one inside another, or the same one twice) under `/libraries`. Inside the container they look like separate folders, so the library overlap check can't detect it, and the same comics would be listed twice and later changed from two places.

The compressed, solid and Blake2 RAR test files were made once with the `rar` program and are in `tests/data/`; changing them needs `rar` again. Part A was measured on one fast Mac, so speed on a home server is still unproven.

The web app assumes it is served at the root of its address.

Check again before a release (last checked 2026-12-25, for 0.1.0, with nothing new): Debian trixie's `libjxl` 0.11.2-0.1~deb13u3 leaves CVE-2026-82522 (container box parser, fixed upstream in 0.12) open as a minor issue with no advisory. Pillow 13.0.0, the latest, bundles Brotli 1.2.0, which has CVE-2026-111497; only its bundled FreeType uses it, for web fonts, which Tankobox does not open. PDFium has a Brotli decoder of its own for PDFs: `pypdfium2` 5.16.0 bundles PDFium 161.0.8216.0, whose Brotli has the fix, and the decoder is off, as `pypdfium2` starts PDFium with config version 2 and it takes version 6 to turn it on. Debian's `libbrotli` and the `brotli` package are fixed.

Debian's `unar` depends on GNUstep, which brings in graphviz, `dpkg-dev`, binutils and perl: most of what the image adds to its base.

## [2026-12-22] Refactor: Application ports

**Objective:**
The application layer depends only on interfaces it owns, not on `infrastructure` or SQLAlchemy (ADR 0001). Behaviour, API and schema stay the same.

**Approach:**
Seven phases after Task 14, each its own pull request (`docs/superpowers/plans/2026-12-22-application-ports.md`): login, jobs, libraries, browsing and search, covers and pages, scanner, finish.

- Phase 1, groundwork and login: done
- Phase 2, jobs: done
- Phase 3, libraries: done
- Phase 4, browsing and search: done
- Phase 5, covers and pages: done
- Phase 6, scanner: done
- Phase 7, finish: done

**Tests:**
Existing tests keep their assertions. Contract tests run against SQLite and in-memory versions, and the layer test covers `application`.

**Risks & Tradeoffs:**
Moving code must not change which reads and writes share a transaction. In-memory versions can drift from SQLite and can't show locking.

## [2026-12-22] Fix: Remove the Pillow advisory exception

**Objective:**
CI's pip-audit ignores GHSA-rr9w-vmjp-9cg9 (CVE-2026-137940, an ImageMath crash) because Pillow 13.0.0 is the latest release and has no fix.

**Approach:**
When a fixed Pillow is released, raise the pin in `uv.lock` and drop `--ignore-vuln` from `.github/workflows/ci.yml` and `CLAUDE.md`.

**Tests:**
pip-audit passes without the exception.

**Risks & Tradeoffs:**
Tankobox does not use `ImageMath`; if it ever does before the fix, the exception is no longer safe.

## [2026-12-23] Fix: The libraries folder itself as a library

**Objective:**
With comics directly in the folder mounted at `/libraries`, "Add library" says it can't see any folders and offers nothing to choose.

**Approach:**
Test-first. The folder listing asks through `LibraryFolders` whether the libraries folder holds anything visible, not whether it has subfolders. The picker lets the top folder be chosen, and the instructions appear only when there is nothing there.

**Tests:**
Port behaviour, the API, a library at the top (overlap, offline), the picker and the add form, and a browser test with comics directly in the mounted folder.

**Risks & Tradeoffs:**
A library of the whole folder leaves no room for another: the overlap message says so.

## [2026-12-23] Fix: A leftover setup or login tab

**Objective:**
With two tabs open before the account exists, the one not used keeps showing the setup form.

**Approach:**
Test-first. On coming back to the setup or login page, ask the server again and move on if there is nothing left to do there.

**Tests:**
Both pages: moving on, staying with what was typed, failed requests, no polling; a browser test with two pages in one context.

**Risks & Tradeoffs:**
A tab that stays in view and is never focused does not change until it is.

## [2026-12-23] Fix: Folder picker and leftover tabs, after review

**Objective:**
A lost mount at the top of the libraries folder must not stop healthy folders from opening, and a leftover setup or login tab must not miss a return.

**Approach:**
Ask whether anything is mounted only at the top, and count an entry that can't be examined. Say at the top what the whole folder is for. Check once more after a return that came during a check, and limit how long a check may take.

**Tests:**
A top entry whose stat fails, for the top and below it; the picker's two hints; a return during a slow check; a check that never answers.

**Risks & Tradeoffs:**
A library of the whole libraries folder can't tell when one of several shared folders has gone away.

## [2026-12-23] Feature: Commands you can read and copy

**Objective:**
Every command and snippet the app shows is readable at any width and copies with one press, and the commands work as written for someone who followed the README.

**Approach:**
One component for them all: the text wraps, and a button copies it, with an older way for pages served over plain HTTP, else selecting it. The compose example names the container `tankobox`.

**Tests:**
The clipboard, the older copy command and neither; the pages that show a command; the example's container name; 320 px and copying in three browsers; the container test.

**Risks & Tradeoffs:**
The older copy command is deprecated. A fixed container name means one install on a computer unless the line is changed.

## [2026-12-23] Feature: When a comic's reading status last changed

**Objective:**
Know, and sort by, when a comic went between unread, in progress and read, which the time it was last read does not say.

**Approach:**
A nullable time beside the reading progress, set only when the status changes. A migration gives saved progress the time it was last read. The comic list carries it and the date added, and can be sorted by it.

**Tests:**
Each change of status and each save that changes none; a late save; the sort both ways; the upgrade of a database with progress in it; 20,000 comics.

**Risks & Tradeoffs:**
For progress saved before this, the time is a best guess.

## [2026-12-23] Feature: reading again, and the read count

**Objective:**
Turning a page of a finished comic puts it back in progress, and each time it is finished is kept, with its date, on the comic's page.

**Approach:**
The reader names each reading (one opening of the reader). The server counts one read for each reading that reaches the end, and keeps what is read as read within that reading, for marks, and for web apps that send no name. A finished place that a newer one took over before it was saved is sent for the history only. Migration 0010 adds the history and gives each finished comic one read.

**Tests:**
The rule under any order and repetition of saves; the upgrade of a database with progress in it; progress and history stored together or not at all; the reader and saver across reloads, failures and overtaking.

**Risks & Tradeoffs:**
A finished place held for a file that has since been replaced is not recorded. Losing or changing progress is the failure to avoid, so anything late moves nothing.

## [2026-12-23] Feature: the list as a table

**Objective:**
The list view says what each column is, shows the column it is sorted by, and shows when each comic's status last changed.

**Approach:**
A sticky header row in `VirtualGrid`, with buttons that sort and turn the order round. Columns that don't fit are dropped, never the comic, its status or the sorted one; on a phone a comic takes two lines. The filter says "Missing comics" and "Unreadable comics".

**Tests:**
Headers, cells, sorting, focus and keys in the unit tests; the sticky header, scrolling, clicking a row and a phone's width in real browsers.

**Risks & Tradeoffs:**
The row's link covers the row, so a date has its own press handling to keep its tooltip.

## [2026-12-23] Feature: status on the covers

**Objective:**
Each cover shows at a glance whether its comic is unread, being read or read, and how often.

**Approach:**
One icon in the cover's top corner: a dot, a ring filled as far as the comic has been read, or a tick with the read count. The shapes differ, so colour carries nothing. "Page 12 of 24" stays under the cover; the word "Read" goes.

**Tests:**
Icon, words and accessible name for each status in the unit tests; where the icon sits, at two widths, in real browsers.

**Risks & Tradeoffs:**
The icon hides a small corner of the cover.

## [2026-12-23] Fix: a list that was never scrolled stays at the top

**Objective:**
Reloading a library, or going Back to it, keeps the heading and search box in view.

**Approach:**
A list opened anew or scrolled to the very top is remembered as that, not as a distance from the grid.

**Tests:**
Unit tests for going back with the same and more above the grid; reload and Back at three places in all three browsers, for covers and list.

**Risks & Tradeoffs:**
A list scrolled part of the way past the heading is still remembered as a distance from the grid.

## [2026-12-23] Fix: two browser tests that fail on Linux

**Objective:**
The browser tests pass where CI runs them, and nothing of the list is cut with other fonts.

**Approach:**
Find each cause on Linux before changing anything.

**Tests:**
The two failing tests, unchanged in what they assert, on Linux and macOS.

**Risks & Tradeoffs:**
Fonts differ between machines; a fit on one proves nothing about another.

## [2026-12-24] Feature: Title and Series columns, and sort indicators

**Objective:**
The list shows the title and the series as columns of their own, and every header that sorts says so with an indicator. Then, in two later changes, several sorts at once.

**Approach:**
- A, web only: two columns, drawn triangles (two outlined, or the one solid of the way it is sorted), and a measured status column. Done.
- B, server: the comics route takes several sorts in order. Done.
- C, web: a press goes ascending, descending, unsorted, and several columns are sorted at once. Done.
- D, web: sorting keeps the last rows and the headers on screen, marked busy, and small faults from the review. Done.
- E, server: the title sorts by what is shown, with migration 0012 (0011 is empty: it held the first rules, and databases of the trial are at it). Done.

**Tests:**
`web/src/list.test.tsx` for which columns show at which width and what they say; `tests/e2e/list.spec.ts` for nothing cut or overlapping, and the indicator as a browser paints it.

**Risks & Tradeoffs:**
A phone's rows are one height, so they allow for the longest status beside the sorted date even where no row has it. The server is told one offset from UTC, so a day near a change of clocks can be an hour out.

## [2026-12-23] Fix: the review of the reading rules

**Objective:**
Reading a finished comic again counts without closing the reader, and no newer place or status is lost on the way.

**Approach:**
Turning on from page 1 after the end starts a new reading; a counted reading that ends again is finished if the report is known to be newer; an owed end's answer sets the stamp only where it made the record; name the rule's arguments; correct the architecture notes.

**Tests:**
Reader tests for what does and does not start a new reading, rule tests for the repeat, and the reviewer's random tests again.

**Risks & Tradeoffs:**
The server can't tell a late repeat from another tab from a real end, so it leaves those.

## [2026-12-23] Fix: the review of the list

**Objective:**
The list's two sorts read apart, nothing of a problem is cut, and keys and focus behave.

**Approach:**
"Title / Series" with only the one in use dark and said to sort; a page is the rows free of the header; focus returns to a header only if nothing has it; a narrow row puts the date under the status when both don't fit; wider date columns.

**Tests:**
Unit tests for the header, paging and focus; browser tests for paging, cutting at several widths with long dates, and the header's outlines.

**Risks & Tradeoffs:**
Narrow rows are a little taller.

## [2026-12-25] Fix: Review comments on the pull requests

**Objective:**
Answer the review comments on the pull requests, each fix in the pull request whose comment it answers.

**Approach:**
Check each comment against the newest code. Where it holds, a failing test and then the smallest fix, written for the code of its own pull request and carried up through the ones above.

**Tests:**
A test for each fix that needs one; every pull request's lint, type checks and web tests; the full Python suite at the heads where the parts of the stack end.

**Risks & Tradeoffs:**
A fix carried up can be lost or changed where a later pull request rewrites the same code, so the top is compared with the fixes made there and reviewed.

## [2026-12-25] Feature: Version numbers and releases

**Objective:**
Releases have SemVer numbers, starting with 0.1.0 as the first release to main. One number, in `pyproject.toml`, feeds what the app shows, the image label, the Git tag and a changelog.

**Approach:**
Two branches. `feature/app-version`: a signed-in `GET /api/about` gives the version, the foot of the home page shows it, `web/package.json` drops its own number, and the Dockerfile's default follows `pyproject.toml`. `feature/changelog`: `CHANGELOG.md` for people who run Tankobox, the steps of a release in `CONTRIBUTING.md`, and where to see the version in the README.

**Tests:**
The API signed in and signed out; the home page with the version and with a failed request; that the Dockerfile, `uv.lock` and the changelog agree with `pyproject.toml`; the image's label in the container test.

**Risks & Tradeoffs:**
The number is written in three files, and a test keeps them equal. The version is not public, so a visitor who has not signed in can't read it.

## [2026-12-25] Feature: Get ready for the first official release

**Objective:**
Before 0.1.0 goes to `main`, the project has what people expect of a public release: a licence, a complete README with a roadmap, an up-to-date contributing guide, and an image they can pull instead of building one (issues #102 and #103).

**Approach:**
Three small pull requests. `feature/publish-image`: a workflow that builds, tests and publishes the image to GitHub's container registry when a release is tagged. `feature/readme`: the README rewritten around that image, with the longer instructions moved to a user guide, and a roadmap from the epics. The licence is Rick's choice, and gets its own.

**Tests:**
The workflow is checked with `actionlint`, and its push, pull, test, join and tag steps were run against a registry on one Mac. The compose example must name the current version. The container test runs against the image that is published, before it gets a tag.

**Risks & Tradeoffs:**
The workflow first runs for real when 0.1.0 is tagged. An image that fails its tests gets no tag, and `latest` moves only once the image is signed. The first package is private until it is made public by hand. The signing step can only be tried on GitHub.

## [2026-12-25] Feature: Automate releases and enforce branch names

**Objective:**
Version numbers, the changelog and the steps after a release are done by GitHub, not by hand. A pull request to `develop` or `main` from a branch with the wrong kind of name can't be merged.

**Approach:**
Two pull requests, after 0.1.0. `feature/branch-names`: a check of the branch's name on every pull request, which the rulesets of `main` and `develop` require. `feature/automatic-releases`: the version and the changelog are worked out from pull request titles, and merging the release tags it, publishes it and brings it back to `develop`.

**Tests:**
Every kind of name that is allowed and refused, for both branches. The release steps on a throwaway copy of the repository.

**Risks & Tradeoffs:**
A required check that never runs blocks every pull request, so the rulesets change only after the checks are on `develop`. A pull request that a workflow opens waits for someone to approve its CI run.

## [2026-12-25] Fix: develop is ahead of main after every release

**Objective:**
After a release, GitHub says that `develop` is a commit ahead of `main`, though no file differs. The commit is the merge of the pull request that brings the release back. When `develop` has nothing newer than the release, both branches should be at the same commit.

**Approach:**
The last job of "Publish release" moves `develop` to the release with a plain push. If `develop` has newer work, or the push is refused, it opens the pull request as before. The push needs a deploy key that is on the bypass list of `develop`'s pull request rule, and that only runs on `main` can read. Rick sets that up, by the steps in `CONTRIBUTING.md`.

**Tests:**
The script against real repositories: nothing newer, newer work, work merged at the last moment, a second run, and a refused push. The workflow with `actionlint`.

**Risks & Tradeoffs:**
Whoever gets the key can add to `develop` without a pull request, but can't rewrite it or reach `main`. The key can be tried only by a real release.

## [2026-12-25] Feature: AGENTS.md for other coding agents

**Objective:**
Coding agents that don't read `CLAUDE.md`, such as Codex, get the same instructions.

**Approach:**
`AGENTS.md` is a copy of `CLAUDE.md` with its own heading. Rick chose a copy over a link.

**Tests:**
Everything after the heading must be the same in both files.

**Risks & Tradeoffs:**
Every change to one file must be made in the other, and the test fails until it is.

## [2026-12-28] Deferred from PR 1 review: two items that land with PR 2

**Objective:**
Two comments on pull request 187 are safe to defer because PR 1 changes no user-visible
behaviour (nothing sets the mark in production until PR 2):

1. Approvals kept while deferred (#5075421419): while the mark is set, keep the approved
   ids a scan neither marked nor found, and clear them when the library settles. Only
   reachable once PR 2's folder-change switch records confirmed comics before the first
   scan; land it with the switch and a test.
2. A displaced comic still looks readable (#5075477467): its parked path (`/1/c001.cbz`)
   offers "Start reading" and opening it answers 409 `outside_library` with advice that
   does not help. The answer — the comic's file is gone and is waiting on the library's
   card, or at least `file_unavailable` — lands with PR 2's card and window.

**Approach:**
Both are noted in the SDD ledger and answered in the pull request's threads, left open.
PR 2's plan picks them up as tasks beside the folder-change switch.

Landed: item 1 in 51254c1 (fix(scan): keep a confirmation while the scan cannot decide
it); item 2 in e3d8e81 (fix(images): say a displaced comic's file is gone and waiting).
The pull request's threads are answered when pull request 2 is pushed.

**Tests:**
Item 1: a confirmed comic put off by one unreadable file is not asked again.
Item 2: opening a displaced comic answers that its file is gone and waiting, not
`outside_library`.

**Risks & Tradeoffs:**
Neither can hurt users before PR 2 lands, because the mark is only set by tests until
then. Leaving the threads open keeps the promise visible.

## [2026-12-28] For pull request 3's plan: the dialog and the library's newest check

**Objective:**
The whole-branch review of pull request 2 suggests the change-folder dialog pre-check
`current()` (GET `/api/libraries/{id}/folder-check`) when it opens: the design keeps a
look-inside result with the library and shows it when "Change folder" is opened again,
which pull request 3's task 8 needs anyway.

**Approach:**
Not in pull request 2. When pull request 3's plan is written, decide whether the dialog
opens on the stored check or always at the picker, and build the rest of task 8 around
the answer.

Landed 2026-12-29, with pull request 3's task 8: the plan decides the dialog opens at
the result when the library's newest check is "running" or "done", and at the picker
otherwise, so the dialog asks for the newest check when it opens. The tests are in
`web/src/folder.test.tsx`.

**Tests:**
Whatever pull request 3's plan asks for.

**Risks & Tradeoffs:**
Opening on a stored check can show numbers a folder change has outgrown; the picker-first
flow is honest and is what is built and tested now.
