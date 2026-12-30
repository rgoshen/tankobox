# Summary

## [2026-12-29 20:55] Commit Summary

**Change Type:** Docs
**Scope:** plan

**Summary:**
The plan of #98 no longer waits for #96. A new task brings the two together before the merge, with tests for both.

**Rationale:**
Rick wants the three stories built at the same time, each in its own worktree. Only the merges have an order, as all three meet in the scanner or the database.

**References:**
- Issue: #98

## [2026-12-29 20:38] Commit Summary

**Change Type:** Docs
**Scope:** plan

**Summary:**
Added the build plan for issue #98, beside its approved design.

**Rationale:**
The rule comes in a pull request of its own, as it touches every comparison in the scanner and must change nothing. The rest is then easier to review.

**References:**
- TODO.md: Docs: Plan for reading PNG pages in full
- Issue: #98

## [2026-12-29 17:42] Commit Summary

**Change Type:** Docs
**Scope:** design

**Summary:**
Added the approved design for telling comics with PNG pages apart by their full pages, with its audit's changelog and the decisions taken.

**Rationale:**
A PNG page's checksum can vary in only 16 bits when one part of it differs, so two comics can be taken for each other. Each comic keeps its old fingerprint beside the new one, so a half-done upgrade is safe and comics without PNG pages are untouched.

**References:**
- TODO.md: Docs: Design for reading PNG pages in full
- Issue: #98

## [2026-12-29 20:55] Commit Summary

**Change Type:** Docs
**Scope:** plan

**Summary:**
The plan of #96 no longer waits for #106, and its second pull request starts from the first.

**Rationale:**
Rick wants the three stories built at the same time, each in its own worktree. Only the merges have an order, as all three meet in the scanner or the database.

**References:**
- Issue: #96

## [2026-12-29 20:29] Commit Summary

**Change Type:** Docs
**Scope:** plan

**Summary:**
Added the build plan for issue #96, beside its approved design.

**Rationale:**
The plan sits with its design, so that merging one pull request gives a builder both. It settles what the design left open, such as which progress counts when both copies were read.

**References:**
- TODO.md: Docs: Plan for keeping progress when a renamed comic can't be opened
- Issue: #96

## [2026-12-29 17:42] Commit Summary

**Change Type:** Docs
**Scope:** design

**Summary:**
Added the approved design for keeping a comic's progress while its file can't be opened, with its audit's changelog and the decisions taken.

**Rationale:**
Today another comic gets the progress after two scans, without a word. Keeping the comics apart loses nothing and can be put right with one press. Waiting until the file opens could block a name for good, and comparing sizes only missed half-copied files.

**References:**
- TODO.md: Docs: Design for keeping progress when a renamed comic can't be opened
- Issue: #96

## [2026-12-29 17:44] Commit Summary

**Change Type:** Docs
**Scope:** README

**Summary:**
The README says near its top what is needed. The install steps begin with where Tankobox will run, and give an SSH tunnel for setting it up on a server or NAS. They also say where to run `id`, what the `config` folder holds, and what a mounted folder is called in the app.

**Rationale:**
The address in step 4 works only on the machine that runs Docker, and the steps did not say what to do on another one. A tunnel needs no change to the example, which stays closed to the network, and sends the new password encrypted. Opening the port to the network was rejected for that reason.

**References:**
- TODO.md: Docs: Clearer steps for installing
- Issue: none; from a review of the README

## [2026-12-29 20:55] Commit Summary

**Change Type:** Docs
**Scope:** plan

**Summary:**
The four parts of #106 are built one after another in one worktree, beside #96 and #98. The design now names a backup before an upgrade by the version that used the database, as its file name does, and is in the same branch as the plans.

**Rationale:**
Rick wants the three stories built at the same time, each in its own worktree. Only the merges have an order, as all three meet in the scanner or the database.

**References:**
- Issue: #106

## [2026-12-29 20:29] Commit Summary

**Change Type:** Docs
**Scope:** plan

**Summary:**
Added the build plans for parts 2, 3 and 4 of issue #106, beside the plan for part 1.

**Rationale:**
One plan for each pull request, as each is merged and tried alone. Restoring at start comes before the button on the page, as it has to work when Tankobox does not start.

**References:**
- TODO.md: Docs: Plans for daily backups, their page and restoring
- Issue: #106

## [2026-12-29 17:50] Commit Summary

**Change Type:** Docs
**Scope:** plan

**Summary:**
Added the plan for the backup before an upgrade, the first part of the approved backup design.

**Rationale:**
It can be released alone, so that there is a way back before #96 and #98 change the database again. Trying it first settled three open points: the copy needs no room in `/tmp`, the lock and the flush work on a shared folder, and a quick check is enough for a copy that `VACUUM INTO` made.

**References:**
- TODO.md: Docs: Plan for the backup before an upgrade
- Issue: #106

## [2026-12-29 17:42] Commit Summary

**Change Type:** Docs
**Scope:** design

**Summary:**
Added the approved design for backing up and restoring the database, with its audit's changelog and the decisions taken.

**Rationale:**
An older version can't use an upgraded database, so an upgrade needs a way back before #96 and #98 change it again. A backup is a checked and flushed copy made with `VACUUM INTO`, as it fails on a damaged database instead of copying the damage. A restore is done by `tankobox serve` on a copy, and is cancelled if anything else has the database open.

**References:**
- TODO.md: Docs: Design for database backups and restore
- Issue: #106

## [2026-12-29 20:17] Commit Summary

**Change Type:** Fix
**Scope:** repository

**Summary:**
Restored two macOS rules in `.gitignore` that the commit before this one had broken.

**Rationale:**
The rules hold a carriage return on purpose. The script that added the new line had read the file as text, which turned each into a line break.

**References:**
- TODO.md: Chore: A folder for scratch files
- Issue: none

## [2026-12-29 20:16] Commit Summary

**Change Type:** Chore
**Scope:** repository

**Summary:**
Git ignores `/.scratch/`, a folder for temporary files.

**Rationale:**
Temporary files get a place of their own, apart from `data/`, which holds private files that must be kept.

**References:**
- TODO.md: Chore: A folder for scratch files
- Issue: none

## [2026-12-29 20:19] Commit Summary

**Change Type:** Chore
**Scope:** web dependencies

**Summary:**
Updated `minimatch` from 11.0.13 to 11.0.25, a security fix, with the two packages it needs. Two exact versions are let through before they are a week old.

**Rationale:**
The check blocks every pull request until the fix is in. Waiting until 2 January was the other way. Leaving this notice out of the audit was rejected, as the exception could stay unnoticed; the two exceptions name exact versions, so they let nothing else through.

**References:**
- TODO.md: Chore: Security fix in a package of the lint tool
- Issue: none; GHSA-p9q2-3w37-w9wr

## [2026-12-29 16:27] Commit Summary

**Change Type:** Fix
**Scope:** ci

**Summary:**
Minor and patch updates of the web app can merge by themselves again. `rate_update.py` now says a branch was made for `develop` if its name begins in one of four known ways. New tests cover a web group update and the branch of every entry of `.github/dependabot.yml`. The workflow runs the default branch's script, so the fix works only once it has reached `main`.

**Rationale:**
A list of whole beginnings fails towards waiting: a branch it does not know is left to a person, security fixes included. Looking for `develop` anywhere in the name was rejected, as a package or a group could be called that.

**Bug Fix Context:**
The script took the third part of the branch name as the target branch. Dependabot names a branch `dependabot/<package manager>/<directory>/<target branch>/<name>` and leaves out a directory of `/`. The web app is in `/web`, so its third part is `web`, and every web update waited with "it was not made for `develop`", as pull request 195 did.

**References:**
- TODO.md: Fix: Web updates that merge by themselves
- Issue: none; seen on pull request 195

## [2026-12-29 16:12] Commit Summary

**Change Type:** Docs
**Scope:** project documents

**Summary:**
Corrected the text in the design spec, `CLAUDE.md`, `AGENTS.md` and `TODO.md` that no longer matched the project: the spike 2 status and open base choice in the spec, the status, repository rules and order of work in the two agent files (with the push rule of 2026-12-29), and the Part B entry in `TODO.md`, which had a list of items left for later that are now settled. Added a `TODO.md` entry for this work.

**Rationale:**
Issue #80. Coding agents read these files as current instructions, so outdated text could send them to a finished branch or a stopped step. Only wrong text changed; correct text was left as it was. The four points from earlier pull request reviews were already corrected, so nothing was changed for them.

**References:**
- TODO.md: Docs: Correct documents that no longer match
- Issue: #80

## [2026-12-29 16:01] Commit Summary

**Change Type:** Chore
**Scope:** dependencies

**Summary:**
The five Python packages that were locked before they were a week old, `fastapi`, `pypdfium2`, `texttable`, `hypothesis` and `pygments`, follow the same rule as the others again. No version changes.

**Rationale:**
Their exemptions were fixed dates, so they also kept the five from any version after 22 December. The locked versions are now more than a week old, so the lock file is accepted without them.

**References:**
- TODO.md: Dependency updates that merge by themselves
- docs/superpowers/plans/2026-12-25-dependency-updates.md: Task 5, Step 6

## [2026-12-29 22:25] Commit Summary

**Change Type:** Docs
**Scope:** release 0.2.0

**Summary:**
The version is 0.2.0, and the changelog has what was merged since 0.1.1.

**Rationale:**
Worked out from the titles of the pull requests, by the "Prepare release" workflow.

**References:**
- CONTRIBUTING.md: Make a release

## [2026-12-29 14:40] Commit Summary

**Change Type:** Fix
**Scope:** web

**Summary:**
The change-folder window now gives the person a way out while the deeper check runs — "Use this folder" when the quick check found some, and "Choose another folder", which cancels the look by making a new check — instead of only Cancel, which left them coming back to the running view. The note of a refused look no longer stands above the result of a look that worked, and a look that finds the check outdated makes the check again by itself, as a refused switch does. The each-second ask ignores a late answer and never has two under way, so a slow answer cannot pull the person back into the look or cover a new check with the old one; moving through the picker's folders counts as a start, so the ask on opening never lands over someone already using the picker. The window no longer says "0 of 0" while the job has no number, the keyboard follows the look into its view, the words of a failed look belong to the heading for a screen reader, and the window opens at a look that failed rather than at a silent picker. The timing tests have a limit of their own, the handlers use the check they already have, and the file ends with a line break.

**Rationale:**
Thirteen comments on pull request 193: the running view trapped the keyboard and offered no way to change the folder until the job ended; a refused look's note stood above later results and its 409 was answered the same way each press; overlapping polls could set state after the window moved on; a slow opening answer could jump a person two folders deep into a result they never asked for; and the states of the look were not all announced or opened at.

**Bug Fix Context:**
Root causes: the running view drew only Cancel; look.onError set the note without the re-check a refused switch gets; look.onSuccess kept the old note; the poll had no liveness guard and could overlap; the opening ask was gated only on choosing a folder, not on moving through the picker; the progress line drew at 0 of 0; the running view took no focus; the failed words were a plain paragraph; and the opening condition counted only "running" and "done". Each is fixed at its cause, with a test that was watched failing first.

**References:**
- TODO.md — Change a library's folder
- Issue: #93

## [2026-12-29 14:24] Commit Summary

**Change Type:** Fix
**Scope:** libraries

**Summary:**
The deeper check is now tied to the check in one transaction — the job and the check's tie to it are written together — so a newer check can never replace the check in between and leave the job orphaned, and the answer to "ask for a look" is built from the check as it is after that transaction. The answer and the "current check" are both read once more when the job has ended and the check is not looked at, because the numbers are always written before the job ends: a look that worked can no longer be answered as failed, and the window no longer stops at "failed" and starts the whole look again. A check already looked inside is answered as it is: nothing is queued again.

**Rationale:**
Three comments on pull request 193: pressing "Look inside the files" on a small folder could answer "failed" although the look worked, the job having ended between the two transactions the answer was built from; a window asking each second could be told the folder could not be read and start the whole look again; and a check that had already been looked inside was read all over again when it was asked for once more.

**Bug Fix Context:**
Root cause: look() enqueued the job in one transaction and tied it in a later one, and built its answer from the check as read before both; current() read the check and its job without a shared snapshot, and _check_of called an ended-but-not-looked job "failed". The fix uses enqueue_in and start_looking in one write transaction, answers from the check read after it, and reads the check once more when the job has ended and the check is not looked at.

**References:**
- TODO.md — Change a library's folder
- Issue: #93

## [2026-12-29 14:20] Commit Summary

**Change Type:** Fix
**Scope:** libraries

**Summary:**
The deeper check's numbers are now recorded as a check of their own: under a check id no check has had before, and with a digest of the comics the numbers were worked out from. A window still showing the quick numbers is therefore refused as outdated and shows the new ones, instead of switching with comics the person was never shown confirmed as missing; and a library that changed between the quick check and the job no longer makes a good result one that can never be used.

**Rationale:**
Two comments on pull request 193: the deeper check changed the not-found list under the same check id, so an older window could approve comics the person was never shown; and the numbers came from the comics on record when the job started, while the check kept the digest from before it, so a scan in between made the switch answer check_outdated however often it was tried.

**Bug Fix Context:**
Root cause: record_looked updated the check row in place, and the handler kept the check's old digest. The fix deletes the row and inserts the looked result under a fresh id, writing the digest of the records the numbers were worked out from; the switch still re-reads the newest check and its digest, so a changed library is still refused — with numbers the person can see and use.

**References:**
- TODO.md — Change a library's folder
- Issue: #93

## [2026-12-29 14:10] Commit Summary

**Change Type:** Fix
**Scope:** libraries

**Summary:**
The deeper check now ends — as for a storage that failed, with nothing recorded — when the new folder lists nothing at all where the quick check had seen files in it. An unmounted share often leaves an empty folder behind, which lists without an error; before, the deeper check took that for "nothing here" and recorded it as done, overwriting good numbers and refusing the right folder "also by their pages", with no button to look again. A folder that was empty when the quick check looked at it is still recorded as done with none found, and is refused.

**Rationale:**
Comment on pull request 193: the quick check found 100 of 120 comics, the machine restarted, and the worker ran the job again before the share was mounted — the good numbers were overwritten with 0 found. A scan calls an unexpectedly empty library offline, and this follows it: the job ends before anything is written, so nothing is recorded, and the window offers the look again.

**Bug Fix Context:**
Root cause: look_inside took an empty listing for "nothing here" and recorded the deeper check's numbers as done. The fix raises StorageUnavailable when nothing is listed but the quick check had seen files — some found, or some new — which ends the job with nothing recorded.

**References:**
- TODO.md — Change a library's folder
- Issue: #93

## [2026-12-29 14:05] Commit Summary

**Change Type:** Fix
**Scope:** libraries

**Summary:**
The deeper check of a library's new folder now goes on past a file it cannot read, as the scanner's own reading does. A file that is not readable — one of mode 000, one that went since the listing, one out of memory, one needing a missing tool — is passed over and stays a new file; the progress and the job's message go on for every file, passed over or not. A share that drops is still seen: a file that is not a readable comic is opened again before it is passed over, and an error from a file ends the job only when the storage has gone away, as the design says a storage failure ends it.

**Rationale:**
Comments on pull request 193: one file of mode 000 failed the whole check, and the window's "Try again" failed the same way each time; a share that dropped mid-read could count a good comic as "not a comic" and record the check as done; and the files passed over stood still in the progress, blanking the job's message. The scanner's `_read_comic` is the model this follows: per-file passing, `check_still_there` after an unreadable file, and a storage failure ending the job.

**Bug Fix Context:**
Root cause: look_inside caught only UnreadableComic, PathOutsideRoot and ToolError per file, so an OSError or a MemoryError propagated and ended the job; the UnreadableComic case passed the file over without looking whether the storage had gone; and the `continue` for a passed-over file skipped its progress write, which also stored an empty message over the job's. The fix catches OSError per file and ends the job only when the storage checks not OK, passes a MemoryError over, opens an unreadable file again with check_still_there, and reports the progress with the message for every file.

**References:**
- TODO.md — Change a library's folder
- Issue: #93

## [2026-12-29 12:38] Commit Summary

**Change Type:** Fix
**Scope:** libraries

**Summary:**
The deeper check now passes over a file it cannot read because a program Tankobox needs is missing — a CBR where unar is not installed, say — per file, as the scanner's own reading does, and the job goes on to record the rest. Before, such a file failed the whole check, and the window's "Try again" could only fail the same way.

**Rationale:**
The whole-branch review of the third pull request: the plan says a file that can't be read as a comic is passed over, and the repository supports running without unar, where a scan completes with a per-file failure. The fix mirrors the scanner: a ToolError is caught per file, logged, and the file is left counted as new; a storage failure still ends the job with nothing recorded, as the design decides.

**Bug Fix Context:**
Root cause: look_inside caught only UnreadableComic and PathOutsideRoot per file, so MissingToolError — a ToolError — propagated and ended the job with nothing recorded. The fix adds a per-file ToolError clause beside them.

**References:**
- TODO.md — Change a library's folder
- Issue: #93

## [2026-12-29 12:09] Commit Summary

**Change Type:** Feature
**Scope:** web, documents

**Summary:**
The change-folder window offers "Look inside the files" when some comics are not found and the deeper check has not run or failed. Pressing it asks for the job, and the window says it can take a while and that the result will be here: the progress is announced once, at the start, in a live region, while the numbers of where it has got are shown but not announced for each file. While it runs the check is asked for each second, and only while the window is open. The window now opens at the library's newest check when it is running or done, and at the picker otherwise, so a result survives closing the window. After looking inside, with none found, the folder is said to be refused also by their pages, and only another folder is offered. A failed look says the folder could not be read to the end.

**Rationale:**
Task 8 of docs/superpowers/plans/2026-12-27-change-library-folder.md, the web half of issue 93's third pull request. The dialog keeps the check it opens with, the check it makes, and the deeper check's in one place, because all three are the library's newest check and the views differ only by where it is. The parked suggestion from pull request 2's review — the dialog pre-checks the library's newest check when it opens — is what "opens at the result" needs, and TODO.md says so. The user guide names what the button is for, including that a comic never read has nothing to compare by.

**References:**
- TODO.md — Change a library's folder; For pull request 3's plan: the dialog and the library's newest check
- Issue: #93

## [2026-12-29 11:43] Commit Summary

**Change Type:** Feature
**Scope:** libraries, worker, API

**Summary:**
The deeper check of a library's new folder is now a job of the long lane: it lists and compares the folder again, reads only the files the quick check could not match one at a time for their fingerprints alone — no cover, no metadata — and matches them with the scanner's own rule, one file and one comic with the same pages. Its numbers are kept with the check, and `POST /api/libraries/{id}/folder-check/look-inside` queues it and answers where it is, with how far it has got.

**Rationale:**
Task 7 of docs/superpowers/plans/2026-12-27-change-library-folder.md, the third pull request of issue 93. The job writes once, at the end, and only while the check is still the library's newest, so a restart of the worker runs it again and a replaced check's job writes nothing. A file that is not a readable comic is passed over; a storage that fails ends the job with nothing recorded, which the check shows as "failed". The new check cancels the job of the one it replaces, and the switch cancels it too, as it cancels every job of the library. A check already being looked inside is not queued again. The card and the live updates go on showing the library's scan, as they filter on the scan kind already.

**References:**
- TODO.md — Change a library's folder
- Issue: #93

## [2026-12-29 09:46] Commit Summary

**Change Type:** Refactor
**Scope:** CI

**Summary:**
Each browser and the timings with 20,000 comics run in checks of their own, beside the two container tests.

**Rationale:**
The three browsers ran one after another in one job, so a pull request waited about 18 minutes. All six checks are entries of one matrix job, which keeps one rule for skipping documentation changes. Building the image once and passing it on was not chosen, as it would make every browser wait for it. The same 84 browser tests and the timings run as before. The four new checks block a merge only once the rulesets require them.

**References:**
- TODO.md — Shorter waits for CI on a branch

## [2026-12-29 09:44] Commit Summary

**Change Type:** Feature
**Scope:** CI

**Summary:**
A newer push to a pull request cancels the CI run of its older commit.

**Rationale:**
23 of the last 100 pull request runs were still going when a newer one started, with about 6 hours of run time left. The group is the pull request's number. A push has none and falls back to its run's id, so runs on develop and main are never cancelled.

**References:**
- TODO.md — Shorter waits for CI on a branch

## [2026-12-29 09:15] Commit Summary

**Change Type:** Docs
**Scope:** SUMMARY.md

**Summary:**
Merged develop into the CI branch and kept both sets of log entries in descending timestamp order.

**Rationale:**
PRs #188 and #190 added entries above the same README summary.

**References:**
- TODO.md — Skip container work for documentation changes

## [2026-12-29 08:30] Commit Summary

**Change Type:** Fix
**Scope:** Container CI on PR #190

**Summary:**
Limit the documentation shortcut to pull requests into develop with a regular README. Always run container tests for releases, hotfixes and pushes. Test downstream step conditions and move the guide text below the commands.

**Rationale:**
Retargeting a stacked PR can change its diff without rerunning CI. A green documentation push could hide a failing build, and a README link can point outside the Docker build context.

**References:**
- TODO.md — Skip container work for documentation changes

## [2026-12-29 08:20] Commit Summary

**Change Type:** Fix
**Scope:** libraries, folder check

**Summary:**
The quick check's unmatched-files list built the union of the alive and gone key sets
inside the loop over the found files — one union per file — so a check of 20,000 comics
took 3.8 s against the design's two, and the scale test caught it. The union is now
built once, before the loop, and the check is quick again: 136 ms for 20,000 comics.

**Rationale:**
The branch-end coverage run failed the scale test after the comparison change. The
per-iteration union was set work on every file against every comic; building the known
keys once keeps the comparison plain and quick, as the design asks.

**Bug Fix Context (if applicable):**
Root cause: `(file.relative_path, file.size) not in alive_keys | gone_keys` inside a
comprehension evaluates the union for every file. Hoisted to known_keys before the loop.

**References:**
- Issue: 93

## [2026-12-29 08:13] Commit Summary

**Change Type:** Docs
**Scope:** SUMMARY.md

**Summary:**
Merged develop after PR #189 and kept the README and CI entries in chronological order, newest first.

**Rationale:**
Both branches added entries at the top of the same log.

## [2026-12-29 08:11] Commit Summary

**Change Type:** Feature
**Scope:** Container CI

**Summary:**
Both required container jobs check the complete diff and skip Docker and Playwright for documentation-only changes. The lint job installs a non-editable wheel to check README packaging.

**Rationale:**
Checking paths keeps mixed changes covered on any branch. Comparing both sides of renames catches files moved out of the build. An unavailable base or empty diff keeps the full checks.

**References:**
- TODO.md — Skip container work for documentation changes

## [2026-12-29 07:55] Commit Summary

**Change Type:** Docs
**Scope:** docs

**Summary:**
The user guide now says what the check does — it looks for each comic at the same place
and size it had — so someone who renamed or rearranged files during the move knows why
their comics show as not found, and that the scan after the switch follows renamed
comics by what is in them. The probe-file sentence includes changing a folder, since the
switch tests writing in the new one. And the README's roadmap no longer promises "more
comic formats" as a plan: taking the finished item out had turned a perhaps into a
promise.

**Rationale:**
The pull request 2 review: the guide's claim that a comic is recognised "by what is in
it, not by its name or where it sits" contradicted the check's path-and-size comparison
for anyone renaming files mid-move; the probe sentence left the switch's write test out;
and the roadmap line had lost its hedge when the finished item came off it.

**References:**
- Issue: 93

## [2026-12-29 07:50] Commit Summary

**Change Type:** Fix
**Scope:** web, folder change

**Summary:**
The window now tells the truth about itself while the switch is on its way: the other
buttons say they cannot be pressed, a slow check has a Cancel like every stage, and a
library with no comics is told so instead of "0 of 0 comics found here." The card hears
of the switch from the mutation's own settling, so a window closed or reset while the
answer is in the air still refreshes the card and announces the scan the switch queued,
even when that scan ends at once. Cancel and Escape from a window opened from the card
leave the focus where the browser puts it; from Edit they leave it on the card, whose
button is gone by then. The two refusal codes the web app translates were missing from
its texts.

**Rationale:**
The pull request 2 review: the buttons looked as if they stopped the switch but the
library moved all the same and the card said nothing until the next live update; a phone
has no Escape, so a slow check had no visible way out; "0 of 0 comics found here."
describes a library with no comics as if the folder held nothing; the announcement gate
only knew the scans the page started, and the switch's scan ended at once after a
rename, unheard; and keepFocus ran on every close, moving the focus off a button that
was still there.

**References:**
- Issue: 93

## [2026-12-29 07:43] Commit Summary

**Change Type:** Feature
**Scope:** Pull request branch names

**Summary:**
Allow `docs/` and `chore/` wherever `feature/` and `bugfix/` are accepted. Update the rejection message, branch tests and contributor and agent guides.

**Rationale:**
Contributors can identify documentation and maintenance work by branch name. The same short-name rules apply, and only releases and hotfixes can target `main`. Versioning still follows pull request titles.

**References:**
- TODO.md — Documentation and maintenance branches

## [2026-12-29 07:40] Commit Summary

**Change Type:** Fix
**Scope:** images, web

**Summary:**
The answer for a displaced comic now says a scan may bring the file back before any card
is answered: "This comic's file is gone. It is waiting for a scan, or for an answer on
the library's card." After a second switch, before its scan has run, the comic still
holds the parked path but the card asks nothing, so the old wording sent people to a
question that is not there.

**Rationale:**
The pull request 2 review: move sets pending_missing to 0 and records the comic as
confirmed, and it stays so until the next scan finishes — which can be long after a
copy, and never if the scan is cancelled or the library goes offline. The wording covers
both cases, in the server's detail and in the web app's translation of the code.

**References:**
- Issue: 93

## [2026-12-29 07:31] Commit Summary

**Change Type:** Docs
**Scope:** README.md

**Summary:**
Moved “Why Tankobox” above Contents and removed its link from the list.

**Rationale:**
Readers now see the origin of the name in the introduction. Contents lists the sections that follow.

## [2026-12-29 07:30] Commit Summary

**Change Type:** Fix
**Scope:** api

**Summary:**
The folder-change routes describe their refusals truthfully: the code is optional,
because most refusals carry only the server's words, and a body too large is listed, as
the routes that take a body already did. The generated types follow.

**Rationale:**
The pull request 2 review: coded_errors made the code required in the description while
overlap, a path outside the libraries folder, the present folder and no such library
answer only the detail, and the two routes with a body did not list 413. The description
and the generated types said what these routes do not do.

**References:**
- Issue: 93

## [2026-12-29 07:20] Commit Summary

**Change Type:** Fix
**Scope:** libraries, api, folder change

**Summary:**
The switch now refuses an older check, or a folder another library has taken, before it
lists or probes anything, so a probe is never run in another library's folder or in an
older check's; and the file system is not asked while the database is locked — the
overlap is checked before the write and again inside it only if the libraries have
changed since, as adding a library does. The answer to the switch carries the scan it
queued, so the card can announce it even when the scan ends at once.

**Rationale:**
The pull request 2 review, with reproductions: a share that stopped answering would have
hung the write lock, and with it every other write; and an older check against a folder
that has since gone answered a refusal about that folder instead of check_outdated. The
scan's id in the answer is what the card's announcement gate needs.

**Bug Fix Context (if applicable):**
Root cause: use() listed and probed the folder, and checked the overlap, in an order that
ran the file system before the refusals, and it ran refuse_overlap inside the write
transaction. The route answered the library, which the web app never read, and the scan
it queued had no id the card could announce.

**References:**
- Issue: 93

## [2026-12-29 07:10] Commit Summary

**Change Type:** Fix
**Scope:** libraries, folder check

**Summary:**
The quick check now compares a comic by the path its file would have — a move parks a
displaced comic under a path no file can have, and the folder holding its own file finds
it — and a file at a comic already marked missing is no longer counted as a new one: the
scan gives the comic back with its progress, and the folder holds it, so it counts in the
total and the found. A folder holding comics marked missing without a question is now
usable instead of being refused as holding none of the library's comics.

**Rationale:**
The pull request 2 review, with reproductions: going back to the old folder after a move
missed the displaced comic, and a library whose comics had been marked missing without a
question was told the right folder held none of them. The comparison goes through
real_path, as the file names and the sort keys do, so one rule knows the parked shape.

**Bug Fix Context (if applicable):**
Root cause: compare_folder matched the record's stored path against the listing, and a
parked path matches nothing; and a missing comic's file was unmatched, so it counted as a
new file and left the folder without any comic it could "find".

**References:**
- Issue: 93

## [2026-12-29 07:05] Commit Summary

**Change Type:** Fix
**Scope:** scan, libraries

**Summary:**
Two confirmations could still be lost after a switch. A comic whose own file the scan
could not read — or that came out damaged — counted as found, so its approval was spent
and the person was asked about it again; and confirming the comics on the card replaced
the kept approvals instead of adding to them. Now a comic the scan could not read or
that came out damaged is undecided, so its approval stays while the mark is up, unless
the comic was followed to another path, which resolves it; and a confirmation adds to
the approvals it already holds.

**Rationale:**
The pull request 2 review, with reproductions for both. The rule written in CLAUDE.md
and AGENTS.md says an approval the scan could not decide is kept for the next scan;
these were the two holes left in it. The moved set now comes out of _apply_moves with
the gone comics, so _finish can tell a comic the scan followed to another path from
one it could not decide at all.

**Bug Fix Context (if applicable):**
Root cause: _finish counted a comic as found unless it was deferred or gone, and a file
that failed to read put its comic in neither, so the approval was spent on a comic the
scan had not resolved at all. approve_waiting set approved_ids to waiting_ids, dropping
the approvals an earlier scan had kept, which were not in waiting_ids.

**References:**
- Issue: 93

## [2026-12-28 21:20] Commit Summary

**Change Type:** Docs
**Scope:** TODO.md

**Summary:**
TODO.md now records, for pull request 3's plan, the review's suggestion that the
change-folder dialog pre-check the library's newest check when it opens.

**Rationale:**
The whole-branch review suggested it, and the design keeps a look-inside result with the
library and shows it when the dialog opens again, which pull request 3's task 8 needs. It
is a planning note, not work for this pull request.

**References:**
- Issue: 93

## [2026-12-28 21:10] Commit Summary

**Change Type:** Docs
**Scope:** docs, pictures

**Summary:**
Two pictures of the change-folder window go into docs/pictures/, one at a 360 px viewport
and one at 1280 px, both after a check that found every comic. The second pull request's
description links them by commit SHA, so they stay viewable after the branch is deleted.

**Rationale:**
The plan asks pull request 2 to carry pictures at 360 and 1280 px. Rick chose committing
them under docs/: a gist refuses binary files and GitHub has no API route for attachments
in a pull request body. Linking by SHA keeps the links valid after the merge deletes the
branch, because the commits land on develop with it.

**References:**
- Issue: 93

## [2026-12-28 21:02] Commit Summary

**Change Type:** Docs
**Scope:** CLAUDE.md, AGENTS.md

**Summary:**
The "Files and scanning" section of both files now records the approvals rule: while the
just-moved mark is up, an approval the scan could not decide — a path it put off, or a
comic it neither marked missing nor found — is kept for the next scan, and settling the
library clears it.

**Rationale:**
The whole-branch review (minor item 2). That section exists for the rules that are easy to
break, and the kept approvals from 51254c1 had a regression test but no written rule. Both
files carry the same instructions and change together; tests/unit/test_agents_file.py
checks it.

**References:**
- TODO.md: Deferred from PR 1 review: two items that land with PR 2
- Issue: 93

## [2026-12-28 21:01] Commit Summary

**Change Type:** Fix
**Scope:** web, folder change

**Summary:**
When a switch was refused as check_outdated the dialog made the check again by itself and
kept that message above the new numbers. If the check made again failed too — the folder
went away — the message was dropped and only the new error showed. It now stays above the
new error, so the thread of what happened is kept. The three new files of this feature
also end with a newline, as the rest of the repository does.

**Rationale:**
The whole-branch review (minor items 3 and 4). The plan says the message stays above the
numbers; with no numbers there is nothing to anchor to, but dropping it lost the
explanation of why a fresh check was running. The trailing newlines are repository-wide
consistency; eslint does not enforce eol-last.

**References:**
- Issue: 93

## [2026-12-28 21:00] Commit Summary

**Change Type:** Fix
**Scope:** libraries, folder change

**Summary:**
A quick check reads the library, lists the candidate folder — which can take seconds on a
big folder or a NAS — and writes the check in a second transaction. If the library was
removed in between, the write met a foreign-key violation and answered 500 with a
traceback. The write transaction now re-checks that the library is still there and answers
404, the way the switch already did.

**Rationale:**
The whole-branch review (minor item 1), the only item with a runtime consequence. The
pattern is the one use() already follows: verify existence inside the write transaction.
The test removes the library between the listing and the write, so the race is made
deterministic rather than interleaved.

**Bug Fix Context (if applicable):**
Root cause: library_check.library_id is a foreign key to the library with on-delete
cascade; inserting a check for a library that has just gone violates it, and nothing
caught it. Rare in a one-admin app — two tabs — and harmless on a retry, which answers
404, but a traceback is a traceback.

**References:**
- Issue: 93

## [2026-12-28 20:11] Commit Summary

**Change Type:** Feature
**Scope:** web, libraries

**Summary:**
A library can now be moved to its folder's new place from the app. Edit has "Change
folder…", and an offline card has "Has its folder moved?"; both open a window that starts
at the folder picker, checks the folder chosen, and says what it found: how many of the
library's comics are there, how many were not (they keep their progress and show as
missing), and how many files are no known comic. "Use this folder" switches the library
and queues a scan; it is not drawn when nothing was found, and when the check was outdated
the dialog makes it again by itself and keeps that message above the new numbers. The user
guide, the README's roadmap and the main design say so now, and the two deferrals from the
first pull request's review are recorded as landed.

**Rationale:**
Issue #93: pointing a library at its folder's new place must keep every comic's progress.
The scanner's rules (pull request 1) and the check and switch (tasks 4 and 5) are the
machinery; this window is how a person works it. The picker opens at the top of the
libraries folder, because an offline library's folder may be gone, and a picker that errored
on open would be a bad first impression. The numbers use the app's usual formatting, and
Cancel is drawn at every stage so each has a visible way out.

**References:**
- TODO.md: Deferred from PR 1 review: two items that land with PR 2
- Issue: 93

## [2026-12-28 18:38] Commit Summary

**Change Type:** Fix
**Scope:** images, comic serving

**Summary:**
A comic a move displaced keeps its record under a path no file can have until the question
on the library’s card is answered. Opening it used to answer 409 outside_library — “Scan the
library again” — which does not help, because only the card’s question ends it. It now
answers 409 file_gone: “This comic’s file is gone. It is waiting for an answer on the
library’s card.” The web app translates the new code. A genuinely outside path (a link that
leads away) still answers outside_library.

**Rationale:**
Rick’s pull request 1 review (#5075477467) asked for exactly this: “for a path that no file
can have, answer that the comic’s file is gone and is waiting for an answer on the library’s
card (or at least file_unavailable), instead of asking for another scan.” The parked path’s
shape (/{id}/…, scanning’s _no_file) is recognised by is_parked beside _no_file, so one
place knows the convention. The check sits in check_readable and cover, mirroring how a
missing comic is answered: pages and the page list refuse before any cache, and the cover
serves a cached cover first (a displaced comic keeps its cover, as a missing one does) and
otherwise answers. The cover job’s own answer is left alone: with cover() checking first, no
job is queued for a parked comic.

**Bug Fix Context (if applicable):**
Root cause: the parked path’s PathOutsideRoot was mapped to OutsideLibraryError, whose
advice (“scan again”) cannot end the state — only the library card’s confirmation can. The
fix answers the true state instead.

**References:**
- TODO.md: Deferred from PR 1 review: two items that land with PR 2
- Issue: 93

## [2026-12-28 17:29] Commit Summary

**Change Type:** Feature
**Scope:** api, folder change

**Summary:**
The folder change is now reachable from the API: `POST /api/libraries/{id}/folder-check` runs the quick check and answers its numbers with 201, `GET /api/libraries/{id}/folder-check` answers the library's newest check or null, and `PUT /api/libraries/{id}/folder` switches to the checked folder and answers the library. An outdated check is refused with 409 `check_outdated`, a folder with none of the library's comics with 409 `nothing_found`, an overlap with 409 as before, a path outside the libraries folder with 422, and PATCH still refuses a path. The generated API types were regenerated. A check of 20,000 comics takes about 0.16 s, well inside the two seconds the design asks for.

**Rationale:**
The design requires the check to be made while the person waits, the switch to name the check it is based on and refuse it if the library or the check changed since, and PATCH to keep refusing a path so the check can't be skipped. GET answers 404 for a library that is not there, like the other per-library routes, so `FolderChange.current` now raises `LibraryNotFound` for a gone library. The two new refusals carry stable codes for the web app to translate; the older ones keep their plain detail.

**References:**
- TODO.md: Change a library's folder
- Issue: 93

## [2026-12-28 16:24] Commit Summary

**Change Type:** Fix
**Scope:** scanning

**Summary:**
A confirmation the scan could not decide now stays approved for the next scan while the library is marked as just moved. Every finished scan used to spend all approvals, even when `_defer` put a confirmed comic's file off because another file could not be read — the next scan then found the comic gone and unconfirmed and asked about it again, exactly what the folder-change switch records confirmations to avoid. The scanner now keeps the approvals of comics it neither marked nor found — a file put off, one the listing could not show, or one gone without being marked — and spends them all when the library settles.

**Rationale:**
Rick's review (#5075421419) prescribed the rule: "while the mark is set, keep the approved ids that this scan neither marked nor found, and clear them when the library settles." The end-to-end test is his reproduction: a confirmed comic, one unreadable file in the first scan, and the second scan marks the comic instead of asking.

**References:**
- TODO.md: Change a library's folder
- Issue: 93

## [2026-12-28 15:38] Commit Summary

**Change Type:** Feature
**Scope:** libraries, folder change

**Summary:**
A library's new folder can now be checked and switched to. `FolderChange.check` lists the folder without opening any file, compares it with the comics on record by path and size, and keeps the numbers as the library's newest check. `FolderChange.current` reads that check back. `FolderChange.use` switches in one transaction: the check's id and the digest of the library's comics are verified again, the overlap with every other library is checked again, the library's jobs are cancelled, the folder changes, the comics the check showed as not found are recorded as confirmed, the library is marked as just moved, and a scan is queued. `CheckOutdated` refuses a stale check, `NothingFound` refuses a folder with none of the library's comics, and the present folder is refused too.

**Rationale:**
The design requires that nothing changes before "Use this folder", that the switch names the check it is based on and refuses it if the library or the check changed since, and that the comics shown as not found are recorded as confirmed so the scan that follows marks them without asking again. The tests go through the real switch and scan, comparing comic ids, progress, history, fields and the library's state before and after: a renamed or re-copied folder keeps everything, a half-copied one marks only what the check showed, and a scan of the old folder writes nothing after the switch.

**References:**
- TODO.md: Change a library's folder
- Issue: 93

## [2026-12-28 15:24] Commit Summary

**Change Type:** Refactor
**Scope:** libraries

**Summary:**
The folder rules LibraryService kept private are now a FolderRules class, shared by adding and — next — changing a library's folder: resolve, subfolders, holds_anything, usable (the old _checked_folder, then _subfolders) and refuse_overlap. LibraryService delegates to it. No change of behaviour: the rules and API tests pass unedited.

**Rationale:**
The check-and-switch use case needs the same folder refusals as adding a library, and duplicating the try/except wrappers would invite the two to drift apart. FolderRules lives in libraries.py because it raises those error classes, and a separate module would be a circular import — the plan allows it to live beside them.

**References:**
- TODO.md: Change a library's folder
- Issue: 93

## [2026-12-28 13:38] Commit Summary

**Change Type:** Refactor
**Scope:** libraries, folder change

**Summary:**
A library's newest check of a new folder is now kept, per the folder-change plan. A `library_check` table holds at most one check per library — its id is never given out twice, and removing the library removes the check. `domain/folder_check.py` holds the quick check's rules: a comic is found if a file at its path has its size, the modified time is not compared, and a comic already missing claims no file. The `FolderChangeRepository` port and its SQLite implementation keep (`replace`, with an id no check has had), read (`find`) and spend (`move`: switches the folder, marks the library just moved, takes the confirmed comics as waiting and approved, clears what a scan left, deletes the check) that check. `SqliteRepositories` wires it as `folder_changes`.

**Rationale:**
The switch will name the check it is based on and refuse it if the library's comics changed since, so the check carries a digest of them and an id that is never reused. The rules follow the approved design: same path and size, with the modified time left out because copying to another drive often changes it. The migration takes the next free number (0015), so the test_db revision references and the title-keys test's rewind to 0010 — which drops what later migrations added — went with it.

**References:**
- TODO.md: Change a library's folder
- Issue: 93

## [2026-12-28 12:05] Commit Summary

**Change Type:** Docs
**Scope:** TODO.md

**Summary:**
Records the two comments on pull request 187 that are deferred to pull request 2, with what each needs: the approvals kept while deferred, which only the folder-change switch can make reachable, and the displaced comic that still looks readable, whose answer needs the library's card to exist.

**Rationale:**
Both deferrals are promises made in the pull request's threads, left open on purpose. Writing them down where the next plan reads keeps them from being lost between pull requests; neither can hurt users before pull request 2, as nothing sets the mark in production until then.

**References:**
- Issue: 93

## [2026-12-28 12:03] Commit Summary

**Change Type:** Test
**Scope:** scanning fuzz

**Summary:**
The fuzz gains the change Rick's review asked for — `replace`, which writes pages no file on disk holds and no record was made from over a file, with a move of the folder when the mark is not up — and settle now asserts the two things the rules add: the comic a replaced file used to hold keeps its pages, and nothing unconfirmed is missing while the mark is set. Two harness fixes came with it, found by the 5000-trial run: settle rescans while anything is put off (three times at most), and `replace` spends its spare seed so `new` and `insert` never write pages a record was not made from.

**Rationale:**
Trial 45: a junk file grew fresh again when the folder moved, its read put off the record whose pages it might be part of, and settle checked records before the next scan decided. Trial 306: `replace` handed out a seed `insert` used again, two files held the same pages, and the scanner correctly refused to guess which record they belonged to — it parked the old one and made new records, breaking the harness's expectation. The scanner was right in both; the harness was wrong. With the two rules switched off the fuzz now fails at once, which is the check the review asked for; with them on, 5000 trials pass.

**References:**
- TODO.md: Change a library's folder
- Issue: 93

## [2026-12-28 11:44] Commit Summary

**Change Type:** Docs
**Scope:** ARCHITECTURE.md

**Summary:**
"Following moved files" now says the just-moved exception: while the library is marked as just moved, a path's record never takes other pages, the pages that arrived get a record of their own, and the record that was there keeps its pages and progress until its file is confirmed gone or found again under its new name.

**Rationale:**
Rick's review asked for it: the document said a file whose pages changed but whose path did not is still the same comic, with no mention of the mark, which is the one case where that does not hold. Wording follows the scanner's rule as written in CLAUDE.md and the design spec.

**References:**
- TODO.md: Change a library's folder
- Issue: 93

## [2026-12-28 10:36] Commit Summary

**Change Type:** Fix
**Scope:** scanning

**Summary:**
Two fixes to the last step, from Rick's review. A scan that could not list every known comic no longer settles the library: a record whose file the listing could not show might take another comic's pages once it can be shown, so the just-moved mark stays until the listing covers everything. And `_prepare` now knows that after a move a held file whose record is protected becomes a comic of its own, so its search text is folded before the write lock is taken instead of folded again under it.

**Rationale:**
The listing gap is reachable with later storages that skip more names; the wrong guess cost a fold of every displaced comic under the lock, about 0.15 s per 10,000. Each has a test: the mocked walk that skips a known comic keeps the mark, and the fold spy sees nothing under the lock when displaced comics' new files lack the old records' titles.

**References:**
- TODO.md: Change a library's folder
- Issue: 93

## [2026-12-28 10:27] Commit Summary

**Change Type:** Fix
**Scope:** scanning

**Summary:**
After a folder move, a record that was never read but has something of the user's — progress, a read mark, a chosen value — is displaced like a fingerprinted one: a different comic at its path gets a record of its own, and the old record keeps its marks and is asked about. The scan works out which never-read records have something of the user's only while the library is marked; a never-read record with nothing of the user's still takes the content, as the plan chose. `CLAUDE.md` and `AGENTS.md` name the exception.

**Rationale:**
Rick's review reproduced a damaged comic marked as read silently taking another comic's pages and its progress after a move, with the library settling and no question asked. The plan's "a comic that was never read still takes the content" was written for records with nothing to lose; `_spare` already worked out which they are, so the rule now protects the rest.

**References:**
- TODO.md: Change a library's folder
- Issue: 93

## [2026-12-28 10:17] Commit Summary

**Change Type:** Fix
**Scope:** scanning, database

**Summary:**
New comics are written together with one flush (`ScanRepository.add_many`) instead of one flush per comic, and comics whose records were removed while the scan was reading join that same batch. A scan that displaces many comics after a folder move no longer holds the write lock for a flush per comic: the 10,000-comic case that took 4.3 to 6.2 s now takes under a second, well inside the 5 s busy timeout CLAUDE.md speaks of. The lock test gains a "the mark" case: 60 displaced comics must fit a bound of one insert each, which the old code missed at 192 statements.

**Rationale:**
Rick's review measured the last step of a displacement-heavy scan crossing the busy timeout, so other writes failed with `database_busy`. `replace_content` was already batched; the per-comic `add` flush and the bookkeeping it dragged along were not. One flush keeps the moves and the new comics in the last step's single transaction, as the crash tests require.

**References:**
- TODO.md: Change a library's folder
- Issue: 93

## [2026-12-28 09:05] Commit Summary

**Change Type:** Test
**Scope:** scanning, random scans

**Summary:**
A test pins the scanner's conservative answer when a deleted copy still waiting for confirmation stands between its pages and its renamed twin: the file gets a new record, both old comics are asked about, and no progress moves between ids. The random scans' list of what they leave out points at the test.

**Rationale:**
Rick's review of pull request 1 noted that the ruling — confirm what waits before each round's changes — leaves this state with nothing watching it, and that a future change letting the scanner guess between two comics of the same pages would pass every test. The guess is the worst possible failure, so the state gets pinned here.

**References:**
- TODO.md: Change a library's folder
- Issue: 93

## [2026-12-28 09:00] Commit Summary

**Change Type:** Fix
**Scope:** scanning

**Summary:**
A just-moved mark is no longer cleared while a file the scan could not read differs from the record at its path: that file has never been read, and once the mark is gone a record taking its pages would give the comic's progress to another file. The spec, the plan, `CLAUDE.md` and `AGENTS.md` say the rule now, and `test_a_file_that_fails_twice_still_holds_the_protection` covers two failures and then a read of other pages.

**Rationale:**
Reviewers found the mark lapsing on a second identical failure — the spec's literal wording ("could not read for the first time") allows it, but the plan's review focus says a path must not lose the protection before it has been read. Rick chose to block settling on the mismatch rather than on any unreadable file, accepting one exotic gap: a file damaged mid-window has its record updated by `mark_damaged`, so its values match and it can still clear the mark; telling that apart from a file damaged before the move needs state the mark does not keep.

**References:**
- TODO.md: Change a library's folder
- Issue: 93

## [2026-12-28 07:40] Commit Summary

**Change Type:** Refactor
**Scope:** scanning

**Summary:**
The scanner obeys the `just_moved` mark: while it is set, a record at a path never takes the pages of another file (the old record keeps its progress, is treated as gone and asked about), every comic that is gone and not confirmed is asked about however few there are, and a finished scan clears the mark once nothing waits and nothing is newly unreadable. `ScannedLibrary` carries the mark, and `record_scan` takes `settled`. The random scans move the library's folder now and then, and confirm what waits before each round's changes.

**Rationale:**
The second of the scanner's two rules from the change-a-library's-folder plan (issue 93): pointing a library at its folder's new place must keep every comic's progress. The 5000-trial random scans found that a deleted copy still waiting for confirmation could block the move of its same-pages twin, leaving the twin's progress on a record headed for missing. Rick decided the scanner stays as planned and is conservative there; the harness now confirms what waits before each round, as a person would answer before renaming, and the edge case is written into the fuzz's list of what it leaves out.

**References:**
- TODO.md: Change a library's folder
- Issue: 93

## [2026-12-28 00:12] Commit Summary

**Change Type:** Refactor
**Scope:** scanning, database

**Summary:**
Libraries carry a `just_moved` mark (migration 0014, server default 0), and `may_be_marked` takes `only_confirmed`: for a library that has just moved, only the comics the user has confirmed as gone are marked missing, however few there are. Test helpers follow the new migration: the upgrade snapshots drop the new column from what they compare, and the fake migration chains from 0014.

**Rationale:**
The first of the scanner's two rules from the change-a-library's-folder plan (issue 93): a wrong folder must not mark a small library's comics missing without asking. Nothing reads the mark yet, so no behaviour changes until the scan uses it.

**References:**
- TODO.md: Change a library's folder
- Issue: 93

## [2026-12-28 00:05] Commit Summary

**Change Type:** Docs
**Scope:** planning, issue 93

**Summary:**
The approved design and implementation plan for changing a library's folder without losing reading progress, with the TODO entry for the feature. They are committed with pull request 1, as the plan says.

**Rationale:**
Rick approved both on 2026-12-27. The plan predates issues 76, 81 and 84, so it was checked against the code: the interfaces still match, the newest migration is 0013, and the two new migrations take 0014 and 0015.

**References:**
- TODO.md: Change a library's folder
- Issue: 93

## [2026-12-28 05:11] Commit Summary

**Change Type:** Docs
**Scope:** release 0.1.1

**Summary:**
The version is 0.1.1, and the changelog has what was merged since 0.1.0.

**Rationale:**
Worked out from the titles of the pull requests, by the "Prepare release" workflow.

**References:**
- CONTRIBUTING.md: Make a release

## [2026-12-27 21:10] Commit Summary

**Change Type:** Fix
**Scope:** browser tests

**Summary:**
A search whose results never come now fails with the word, the number expected and the name expected, not only with a timeout. A comment and the plan say that for "台", which has no `keydown`, the time a busy page keeps the `input` event waiting is not counted. What is measured is unchanged. Seen to fail with a wrong name. Final run, three samples each: "series" 316, 312, 330 ms; "aardvark" 297, 297, 294 ms; "灯台" 291, 309, 296 ms.

**Rationale:**
The timeout is caught and kept as the cause, so that waiting works as before and nothing is added to the time measured.

**References:**
- TODO.md: Search timed in a real browser
- Issue: GH-87
- Pull request 185

## [2026-12-27 21:04] Commit Summary

**Change Type:** Feature
**Scope:** browser tests

**Summary:**
The timing test with 20,000 comics also times searches for a common word, a rare one and Japanese text. The last of its generated series has a Japanese name. Measured on one Mac, from the last key to the results, three samples each, in two runs: "series" 296, 298, 313 and 311, 329, 314 ms; "aardvark" 295, 296, 296 and 297, 296, 296 ms; "灯台" 308, 308, 309 and 323, 307, 307 ms. All are under 500 ms. In the same runs the grid took 225 to 259 ms and a page turn 2 to 29 ms. The test was seen to fail with 300 ms added to every search or to one, with an earlier word's results, with a wrong name, and before the Japanese series existed.

**Rationale:**
It times from the last key press to the names on screen, so the box's pause counts, as it does for a person. The slowest sample must meet the limit, as for the grid: a median would hide a search that is slow now and then. The test also fails if more than the pause passes before the last key, as the word without its last letter is then searched for. That took 4 to 6 ms here, so no sample is tried again for it.

**References:**
- TODO.md: Search timed in a real browser
- Issue: GH-87

## [2026-12-27 20:53] Commit Summary

**Change Type:** Fix
**Scope:** config folder

**Summary:**
The log advises `chmod` for a folder of ours whose permissions forbid writing, `chown` for one of another user, and both where both are wrong. A linked `thumbnails` is said to be a link. A closed `cache` folder is counted once. The user guide agrees. The container test passed, so its boxes in the plan are ticked.

**Rationale:**
Who owns each folder and what its owner may do are asked of the folder itself. Where neither is wrong, the log points at a read-only disk instead of a command that changes nothing.

**Bug Fix Context (if applicable):**
Found in review. `chown` to the user that already owns a folder changes nothing, so the warning came back at every start. A linked `thumbnails` was reported as "Not a directory". With `cache` closed, it and `pages` below it were counted as two.

**References:**
- TODO.md: What a killed or misconfigured container leaves in `/config`
- Issue: GH-84

## [2026-12-27 20:37] Commit Summary

**Change Type:** Test
**Scope:** covers view, browser tests

**Summary:**
`covers.spec.ts` now checks that a long name in a title has two lines, and that beside a problem it has one. The second check spaces the text as WCAG 1.4.12 allows, so that the problem takes two lines in any font. `SPACED` and `addRule` moved to `web/e2e/measure.ts`, for both views' tests.

**Rationale:**
Review found that the test passed without the title styles, and that in the Mac's font the problem fitted on one line, so the one-line rule beside it was never tried. Lines are counted in the height of the numbers' line, so no font's height is assumed. Each check was seen to fail with its rule taken out, in all three engines. Spaced text was chosen over larger text, which would cut the problem itself at 200%.

**Bug Fix Context (if applicable):**
The assertions did not create or measure the conditions that their comments named.

**References:**
- TODO.md: The volume and number under a cover
- Issue 76

## [2026-12-27 20:32] Commit Summary

**Change Type:** Docs
**Scope:** config folder, container test

**Summary:**
The user guide says what to do about owners with `--user`, and that the page cache can't be a link. `ARCHITECTURE.md`, `CLAUDE.md` and `AGENTS.md` say when half-written covers are removed. `test_container.sh` checks the removal and the log of folders that can't be written to.

**Rationale:**
The log can't repair a folder, so the guide has to say what will. The changes to `test_container.sh` pass `bash -n` and `shellcheck` but have not been run.

**References:**
- TODO.md: What a killed or misconfigured container leaves in `/config`
- Issue: GH-84

## [2026-12-27 20:32] Commit Summary

**Change Type:** Fix
**Scope:** covers, tests

**Summary:**
Tests for a folder of covers that may be written to but not listed, and for one that becomes a link between listing and opening.

**Rationale:**
Both are ways for the clean-up at start to fail at one folder, and it has to name it and go on with the rest. No test reached either. Each was seen to fail with its handler taken out.

**References:**
- TODO.md: What a killed or misconfigured container leaves in `/config`
- Issue: GH-84

## [2026-12-27 20:25] Commit Summary

**Change Type:** Fix
**Scope:** page cache

**Summary:**
The clean-up at start passes over linked folders and files in the page cache. A `cache` or `cache/pages` that is itself a link is not used, and the log says to mount the folder instead. Pages are still served.

**Rationale:**
Rick's choice on 2026-12-27: keeping within the limit means removing folders, which through a link are outside `/config`. Leaving such a link working was the other choice. It is treated as a comic too large for the cache, so no new path is needed to serve pages.

**Bug Fix Context (if applicable):**
`is_dir()` follows links, so `.tmp` files were deleted at the other end of a linked folder, and through a linked `cache/pages` whole folders were.

**References:**
- TODO.md: What a killed or misconfigured container leaves in `/config`
- Issue: GH-84

## [2026-12-27 20:24] Commit Summary

**Change Type:** Fix
**Scope:** file names

**Summary:**
Review fix. "No." after a word for volume, as in "Robot Volume No. 8 - 12巻", numbers the volumes, so it stays a range with no volume.

**Rationale:**
The rule asks for a title before the "No.", and "Volume", "Vol", "第", "全" or "巻" is not one. These names were read as ranges before this fix, and are again.

**Bug Fix Context (if applicable):**
Any word before "No." was taken for part of a title, so these ranges were given their last volume.

**References:**
- TODO.md: A volume after a spaced dash
- Issue: GH-81

## [2026-12-27 20:24] Commit Summary

**Change Type:** Fix
**Scope:** config folder

**Summary:**
At each start, one line in the log for covers and one for pages names the folders in `/config` that Tankobox can't write to, the user it runs as, and the `chown` command to run.

**Rationale:**
They are reported and not repaired, as without root there is no safe way. The user is read from the process, as `PUID` means nothing with `--user`. The test for whether a cover can be saved now shares the same check (`config_access.closed_folder`).

**Bug Fix Context (if applicable):**
With `--user`, or where `chown` is refused, a changed user left folders that nothing gave back. Covers answered 503 with nothing in the log, and pages were served but not kept, with a traceback for each.

**References:**
- TODO.md: What a killed or misconfigured container leaves in `/config`
- Issue: GH-84

## [2026-12-27 20:22] Commit Summary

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

## [2026-12-27 20:21] Commit Summary

**Change Type:** Fix
**Scope:** file names

**Summary:**
A word that ends in "no" after an accented letter is no longer taken for "No.", so "Robot Péno 8 - 12巻" stays a range with no volume.

**Rationale:**
The rule asks for the word "No". Naming the Latin letters keeps "怪獣No." working, where a Japanese letter comes straight before it.

**Bug Fix Context (if applicable):**
Only the letters A to Z were counted as part of a word, so a real range after such a word was given a volume.

**References:**
- TODO.md: A volume after a spaced dash
- Issue: GH-81

## [2026-12-27 20:20] Commit Summary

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

## [2026-12-27 20:19] Commit Summary

**Change Type:** Docs
**Scope:** contributor instructions

**Summary:**
`CLAUDE.md` and `AGENTS.md` say to draw a comic's name through `Name`, and that a caption under a cover has room for four lines.

**Rationale:**
The rows are placed by number and never measured, so a line too many would run into the next cover.

**References:**
- TODO.md: The volume and number under a cover
- Issue 76

## [2026-12-27 20:19] Commit Summary

**Change Type:** Test
**Scope:** covers view, browser tests

**Summary:**
`tests/e2e/covers.spec.ts` checks long names and numbers under covers: what is cut, what is read and shown on hover, and that no caption runs into the next row, with a progress status and a missing file. `cut` and `under` moved from `list.spec.ts` to `web/e2e/measure.ts`. Linted and type-checked; not yet run against the container.

**Rationale:**
Only a browser that lays the page out can show what is cut. No pixel width of one font and no number of columns is asserted.

**References:**
- TODO.md: The volume and number under a cover
- Issue 76

## [2026-12-27 20:17] Commit Summary

**Change Type:** Fix
**Scope:** covers view

**Summary:**
Under a cover, a long series name is cut and the volume and number stay. In a title they take a line of their own when they don't fit beside the name. Hovering over the line under a title shows all of it.

**Rationale:**
The list's `Name` is shared, so both views follow one rule. The list's single line was not used for titles, as it would show less of the name than before. A taller cell was not needed: a comic named by its series has no second line. Cells keep their height (Rick's choice).

**Bug Fix Context (if applicable):**
The name was one text cut at its end, which is where the volume and number are.

**References:**
- TODO.md: The volume and number under a cover
- Issue 76

## [2026-12-27 20:15] Commit Summary

**Change Type:** Fix
**Scope:** file names

**Summary:**
A number that a title calls "No.", as in "Kaiju No. 8 - 12巻", stays in the series, and the volume after the dash is read. Ranges still give no volume.

**Rationale:**
"No." is the only sign in the name itself that tells the two apart. A 1, or a "No." with no title straight before it, may begin a range, so those stay as they were. Rick decided that "Robot 8 - 12巻", with no "No.", stays a range.

**Bug Fix Context (if applicable):**
Two rising numbers with a spaced dash between them were always taken for a range.

**References:**
- TODO.md: A volume after a spaced dash
- Issue: GH-81

## [2026-12-27 18:00] Commit Summary

**Change Type:** Fix
**Scope:** Node version

**Summary:**
`web/.node-version`, `engines.node` and `CONTRIBUTING.md` say Node 24.24.0, as the `Dockerfile` does. A test checks that they agree. `TODO.md` says that the switch to `main` as the default branch is done.

**Rationale:**
CI should test on the Node that builds the image. A test was chosen over a reminder in the documents, which was there and was not enough.

**Bug Fix Context (if applicable):**
Dependabot raised Node only in the `Dockerfile` (pull request 173), and nothing compared it with the other places.

**References:**
- TODO.md: One version of Node
- Pull request 173

## [2026-12-27 15:10] Commit Summary

**Change Type:** Fix
**Scope:** web app tools

**Summary:**
TypeScript 7.1.2 checks the types, as `@typescript/native`. `typescript` is now `@typescript/typescript6`, for the tools that need the old JavaScript API. `CONTRIBUTING.md` and `.github/dependabot.yml` say that both are raised by hand.

**Rationale:**
It is how the TypeScript team and `typescript-eslint` say to run the two side by side. Staying on 5.9 would have kept Dependabot's pull request open or ignored. The built web app is the same, byte for byte, as with 5.9.3.

**Bug Fix Context (if applicable):**
TypeScript 7 does not have the old API (`ts.factory` is undefined), so `check:api` stopped in `openapi-typescript`, and `lint` in `typescript-eslint`, which refuses 7. CI showed only the first.

**References:**
- Pull request 176

## [2026-12-27 12:23] Commit Summary

**Change Type:** Fix
**Scope:** dependency updates and releases

**Summary:**
Review fixes. An update that `develop` was merged into without a conflict is still Dependabot's. A branch not made for `develop` is never merged by itself. A re-run of "open the pull request" goes on if the release branch is the one it would make. `CONTRIBUTING.md` says how to bring `main` level by hand, and that a revert counts only once it is on `main`.

**Rationale:**
Found by review before the switch.

**Bug Fix Context (if applicable):**
`gh pr update-branch` on a security fix of a tool would have stopped `main` being brought level until the next release. A moved fix that Dependabot rebased would have merged by itself. A reverted update would have been proposed again while the revert's `ignore` entry was only on `develop`.

**References:**
- TODO.md: `main` as the default branch

## [2026-12-27 12:13] Commit Summary

**Change Type:** Docs
**Scope:** dependency updates

**Summary:**
The documents and comments say that `main` is the default branch, that the `automation` environment accepts only `main`, and how to take a security fix.

**Rationale:**
They described `develop` as the default. The image scan now builds `main`.

**References:**
- TODO.md: `main` as the default branch

## [2026-12-27 12:13] Commit Summary

**Change Type:** Feature
**Scope:** dependency updates

**Summary:**
Dependabot's pull requests to `main` are moved to `develop`, titled, and left for a person.

**Rationale:**
Security fixes are opened against the default branch only, which is to be `main`. They don't merge by themselves: their checks ran against `main`, and whether Dependabot keeps working with a moved pull request is not yet known.

**References:**
- TODO.md: `main` as the default branch

## [2026-12-27 12:12] Commit Summary

**Change Type:** Fix
**Scope:** releases

**Summary:**
"Prepare release" sends the release's commit to GitHub through its API, on no branch, and the job with the App's key makes `release/X.Y.Z` for it. Nothing is pushed with the built-in token.

**Rationale:**
With `main` as default, the built-in token may not push `develop`'s commit once a workflow differs between the two. The run fails if GitHub's tree differs from the local one. It has not run against GitHub yet.

**Bug Fix Context (if applicable):**
It would have stopped releases after any update of a GitHub Action.

**References:**
- TODO.md: `main` as the default branch

## [2026-12-27 12:11] Commit Summary

**Change Type:** Docs
**Scope:** dependency updates

**Summary:**
The plan for making `main` the default branch. The design is marked approved, and the preparing job, not the job with the App's key, sends the release's commit.

**Rationale:**
The key's job then only makes a branch. Passing the files to it would have meant large job outputs or an action beside the key.

**References:**
- TODO.md: `main` as the default branch

## [2026-12-27 12:08] Commit Summary

**Change Type:** Docs
**Scope:** dependency updates

**Summary:**
The design for making `main` the default branch, and its `TODO.md` entry.

**Rationale:**
Rick asked for the layout `task-tracker` has. The setting alone would stop the merging of updates and some releases, and send security fixes where they can't merge. Rick chose to move security fixes to `develop`.

**References:**
- TODO.md: `main` as the default branch

## [2026-12-27 12:07] Commit Summary

**Change Type:** Docs
**Scope:** dependency updates

**Summary:**
`.github/dependabot.yml` and `CONTRIBUTING.md` say what starts Dependabot's first check.

**Rationale:**
No version check had run since the setup. The file reached `develop` about two minutes before `develop` became the default branch, so no commit ever changed it there. GitHub's documents do not say what a change of default branch does, so this is inferred from the times. Changing the file is also what starts the check now, as the button needs a signed-in browser.

**References:**
- TODO.md: Dependency updates that merge by themselves

## [2026-12-26 21:35] Commit Summary

**Change Type:** Docs
**Scope:** dependency updates

**Summary:**
`CLAUDE.md`, `AGENTS.md`, `TODO.md` and the plan say that automatic updates are set up: `develop` is the default branch and requires the nine CI checks, the GitHub App and the Actions policy are in place.

**Rationale:**
They still said it was to come.

**References:**
- TODO.md: Dependency updates that merge by themselves
- docs/superpowers/plans/2026-12-25-dependency-updates.md: Task 5

## [2026-12-26 11:21] Commit Summary

**Change Type:** Docs
**Scope:** dependency updates

**Summary:**
`CONTRIBUTING.md` says that closing a grouped Dependabot pull request ignores nothing, and how to leave a package out instead; that a security fix may need more than one young version let through; and that a release prepared by hand does not look for a hotfix.

**Rationale:**
Most minor and patch updates come in groups, so a group closed as before would have come back and merged by itself.

**References:**
- docs/superpowers/plans/2026-12-25-dependency-updates.md: Task 4
- Review of the fixes for pull request 166

## [2026-12-26 10:52] Commit Summary

**Change Type:** Fix
**Scope:** releases

**Summary:**
"`X.Y.Z` is not in this branch" now sends people to the last "Publish release" run first: if its "release" job failed, running its failed jobs again makes the release on GitHub and brings it back to `develop`. The message of `prepare_release.py` points to that entry.

**Rationale:**
The entry said only to merge `main`.

**Bug Fix Context:**
The tag is pushed before the release is made, so a release page that failed left the tag in place, and merging by hand left the version with no release on GitHub while every run was green.

**References:**
- Pull request 167, review comments
- CONTRIBUTING.md: If the daily run fails

## [2026-12-26 10:48] Commit Summary

**Change Type:** Docs
**Scope:** dependency updates

**Summary:**
`CONTRIBUTING.md`, `CLAUDE.md` and `AGENTS.md` say what the review fixes changed: the week for indirect Python packages and how to let a security fix through, new lock-file majors waiting, the four new held names, what a closed release contains, and that a pushed hotfix goes first.

**Rationale:**
On uv 0.14.0, `NAME = false` is recorded by a new lock, and taking it out while the version is young fails `uv lock --check`, so the exemption stays for the week.

**References:**
- Pull requests 163 to 165, review comments
- docs/superpowers/specs/2026-12-25-dependency-updates-design.md

## [2026-12-26 10:48] Commit Summary

**Change Type:** Docs
**Scope:** dependency updates

**Summary:**
Reverting an update now takes an `ignore` entry in the same pull request, and the revert is titled by the update: `fix:` for a `fix(deps)` one, `chore:` for a `build(deps)` one. A test pins what each title does to the daily run.

**Rationale:**
Reverting a merged update does not tell Dependabot to leave the version out. A `fix:` revert of a development tool would hold back every automatic release. GitHub's pages do not settle whether `ignore` holds back security updates here, as every entry sets `target-branch`, so the document says to watch the alerts.

**References:**
- Pull request 166, review comments
- CONTRIBUTING.md: What to do with one that waits

## [2026-12-26 10:40] Commit Summary

**Change Type:** Fix
**Scope:** releases

**Summary:**
The job that may push runs nothing that updates itself unread. `decide_release.py` runs on the runner's own Python before anything is installed, and preparing a release installs only `git-cliff`, from a `release` group that `dev` includes. Tests hold the scripts to 3.12 syntax and the order of the steps.

**Rationale:**
No locked version changed. On a copy, `uv sync --locked --only-group release` installed one package, both uses of `uv version` installed nothing more, and `prepare_release.py` worked.

**Bug Fix Context:**
The job started Python with every development package, whose minor updates merge unread and could run code as it started.

**References:**
- Pull request 165, review comments
- docs/superpowers/specs/2026-12-25-dependency-updates-design.md

## [2026-12-26 10:38] Commit Summary

**Change Type:** Fix
**Scope:** releases

**Summary:**
While a `hotfix/*` branch is on origin, the daily run prepares nothing and warns. Preparing a release by hand is unchanged.

**Rationale:**
An automatic release would take the hotfix's version, so the hotfix would merge and never be published. A branch that is not pushed yet can't be seen, and a merged one that is not deleted still counts.

**Bug Fix Context:**
Only `release/*` branches were looked for.

**References:**
- Pull request 165, review comments
- docs/superpowers/specs/2026-12-25-dependency-updates-design.md

## [2026-12-26 10:38] Commit Summary

**Change Type:** Fix
**Scope:** releases

**Summary:**
A release's pull request that a person closed no longer hides an update it did not contain. The daily run fetches the head of the last closed one and `decide_release.py --closed-head SHA` leaves out only the updates that commit has.

**Rationale:**
By time, an update merged while the pull request was open counts as older than its closing, though the release never had it. The branch is deleted, so the head is fetched as `refs/pull/N/head`; a fetch that fails fails the run.

**Bug Fix Context:**
`--closed` took the closing time, so such an update, which can be a security fix, waited for the next one with every run green.

**References:**
- Pull request 165, review comments
- docs/superpowers/specs/2026-12-25-dependency-updates-design.md

## [2026-12-26 10:29] Commit Summary

**Change Type:** Fix
**Scope:** dependency updates

**Summary:**
An update whose lock file gives a package a major version it did not have waits for a person, a new package included. The rating reads GitHub's comparison of the dependencies at the pull request's two ends, and waits too if that lists nothing for a changed lock file or can't be read. A comparison that fails fails the rating, so auto-merge is turned off.

**Rationale:**
The commit message names only what Dependabot raised, not what had to move with it. The comparison is one response (no pages seen at 292 entries) and needs `contents: read`, which the job has. More updates will wait, mostly of the web tools.

**Bug Fix Context:**
A minor update could take an indirect package to a new major version and merge by itself.

**References:**
- Pull request 164, review comments
- docs/superpowers/specs/2026-12-25-dependency-updates-design.md

## [2026-12-26 10:29] Commit Summary

**Change Type:** Fix
**Scope:** dependency updates

**Summary:**
Updates of `py7zr`, `rarfile`, `git-cliff` and `astral-sh/setup-uv` wait for a person.

**Rationale:**
The code uses parts of the first two that are not documented, and the other two run where releases are prepared. A pull request of its own would otherwise still merge by itself.

**References:**
- Pull request 164, review comments

## [2026-12-26 10:25] Commit Summary

**Change Type:** Fix
**Scope:** dependency updates

**Summary:**
Review fixes of the Dependabot settings. `py7zr`, `rarfile`, `git-cliff` and `astral-sh/setup-uv` are updated on their own, not in a group. Node stays on its major version, in the image and in `@types/node`. uv takes no Python package less than a week old (`exclude-newer`), with dated exemptions for the five that were locked younger. The plan has a step to remove them, and nothing says any more that security fixes are not held back.

**Rationale:**
Dependabot's cooldown covers only the package it raises, so an indirect package hours old could get in. No locked version changed. The tests of the settings now require their entries to be there and allow more, as a person adds an `ignore` entry when they revert an update.

**Bug Fix Context:**
A newer major version offered by Dependabot hid the updates of Node 24. The pinned packages and `git-cliff` were grouped, so their updates could not be read apart.

**References:**
- Pull request 163, review comments
- docs/superpowers/specs/2026-12-25-dependency-updates-design.md

## [2026-12-25 23:05] Commit Summary

**Change Type:** Docs
**Scope:** release workflow

**Summary:**
`CONTRIBUTING.md` says that running all jobs again opens no `bugfix/merge-X.Y.Z` pull request, and which title one opened by hand needs.

**Rationale:**
With newer work on `develop`, a repaired release is still not brought back, and the title GitHub would suggest is refused by the title check.

**References:**
- docs/superpowers/plans/2026-12-25-dependency-updates.md: Task 4
- Review of the release fix

## [2026-12-25 23:02] Commit Summary

**Change Type:** Fix
**Scope:** release workflow

**Summary:**
The "release" job of "Publish release" also runs when nothing is new, so running all jobs again makes a release that is missing for a tag. `CONTRIBUTING.md` says so, and says what to do when there is no `bugfix/merge-X.Y.Z` pull request.

**Rationale:**
The tag is pushed before the release is made. If only making the release failed, a run of all jobs skipped "publish" and so "release", went green and left the version without a release page. Each step of the job already does nothing if its work is done, and `new` is false only when the tag exists, so it can't tag an image that was not published.

**References:**
- docs/superpowers/plans/2026-12-25-dependency-updates.md: Task 3
- Re-review of the final fixes

## [2026-12-25 22:48] Commit Summary

**Change Type:** Docs
**Scope:** dependency updates

**Summary:**
`CONTRIBUTING.md` says to close a release whose only lines are an update and its revert, and how to turn the scheduled workflows on again after GitHub turns them off. The header of "Image scan" says that it builds `develop`, not what was released.

**Rationale:**
Removing both lines would leave a version with no lines, which a test refuses. A schedule that is off fails nothing, so it has to be known in advance. With `develop` as default, the weekly scan no longer looks at the released code.

**References:**
- docs/superpowers/plans/2026-12-25-dependency-updates.md: Task 4
- Final review of the branch, finding 4

## [2026-12-25 22:47] Commit Summary

**Change Type:** Test
**Scope:** dependency updates

**Summary:**
Tests for what `dependency-updates.yml` runs on, whose pull requests it rates, what it checks out and keeps, and the three permissions of the App's token.

**Rationale:**
Each line was changed or removed in turn and a test failed, then the file was put back. No test failed for them before. The whole of each `with` is compared, so that an added permission or input fails too.

**References:**
- Final review of the branch, finding 4

## [2026-12-25 22:46] Commit Summary

**Change Type:** Fix
**Scope:** release automation

**Summary:**
The text of a release pull request that waits now also names an update that someone changed, and a fix that only `main` has.

**Rationale:**
The person who merges it reads the changelog there, so it says when something is missing from it.

**Bug Fix Context:**
`decide_release.py` also answers "wait" for those two, and the text left them out; the changelog does not list a fix that only `main` has.

**References:**
- Final review of the branch, finding 4

## [2026-12-25 22:45] Commit Summary

**Change Type:** Docs
**Scope:** dependency updates

**Summary:**
The setup steps add an Actions policy, before `develop` becomes the default branch, that lets `dependency-updates.yml` alone run on `pull_request_target`: in `CONTRIBUTING.md` as a settings page and an API call, in the design, in Task 5 of the plan and in the workflow's header.

**Rationale:**
The event stays `pull_request_target`, so that a pull request can't change what runs beside the App's key. The policy names one file, as the events of a policy are the only ones allowed. The request body follows GitHub's REST schema; its documentation shows no example of a workflow path, so the policy is read back and the first run watched.

**Bug Fix Context:**
GitHub blocks `pull_request_target` by default in public repositories, and this one has no policy, so the workflow would never have run.

**References:**
- docs/superpowers/plans/2026-12-25-dependency-updates.md: Task 5
- Final review of the branch, finding 1

## [2026-12-25 22:45] Commit Summary

**Change Type:** Fix
**Scope:** dependency updates

**Summary:**
Each entry of `.github/dependabot.yml` allows 20 open pull requests.

**Rationale:**
Major and held updates are left open on purpose. 20 is far above what is expected to wait at once.

**Bug Fix Context:**
Dependabot opens at most five version-update pull requests per entry by default, so five waiting ones would have stopped every update of that ecosystem.

**References:**
- Final review of the branch, finding 3

## [2026-12-25 22:45] Commit Summary

**Change Type:** Docs
**Scope:** release automation

**Summary:**
`CONTRIBUTING.md` says that the deploy key also pushes the tag and the merge branch, and how to finish a release whose "release" job failed. `CLAUDE.md`, `AGENTS.md` and the design name the tag push. The plan says to watch the first one.

**Rationale:**
"`main` has moved on" is no longer why the tag would be refused. No documentation says that a deploy key is exempt from GitHub's workflow rule, so the first real tag is checked and not assumed.

**References:**
- docs/superpowers/plans/2026-12-25-dependency-updates.md: Task 5
- Final review of the branch, finding 2

## [2026-12-25 22:45] Commit Summary

**Change Type:** Fix
**Scope:** release automation

**Summary:**
The "release" job of "Publish release" pushes the tag with the deploy key, then publishes the release of that tag (`--verify-tag`, no `--target`). The "develop" job creates `bugfix/merge-X.Y.Z` with a push instead of an API call.

**Rationale:**
The `develop` environment already gives the key to runs on `main`. The checkout keeps the built-in token when no key is set, which works while the workflows are the same. A tag that is there is never moved.

**Bug Fix Context:**
GitHub does not let the built-in token make a release or a ref for a commit whose workflows differ from the default branch's. With `develop` as default, a workflow change merged there during a release would have failed the "release" job after the image was published, and no rerun would help.

**References:**
- docs/superpowers/specs/2026-12-25-dependency-updates-design.md
- Final review of the branch, finding 2

## [2026-12-25 22:27] Commit Summary

**Change Type:** Docs
**Scope:** dependency updates

**Summary:**
`CONTRIBUTING.md` now says what the daily run does after a closed release or level pull request, how a reverted update is put into a release, which failures recover by deleting the branch, and that "Prepare release" run by hand stops with "Nothing to release" for a level.

**Rationale:**
Each sentence was checked against `decide_release.py` and `prepare_release.py`. Preparing by hand is not an alternative to removing a changelog line, as both build the changelog from the same titles.

**References:**
- docs/superpowers/plans/2026-12-25-dependency-updates.md: Task 4
- TODO.md: Dependency updates that merge by themselves

**Change Type:** Docs
**Scope:** dependency updates

**Summary:**
Corrects the documents on how releases and updates behave, checked against `decide_release.py`, `rate_update.py`, the workflows and their tests: when the daily run releases, waits or does nothing; reverts; hotfixes; failed checks; Node and uv images; the lock files that name versions; and the failure cases. `TODO.md` regains its blank line before the next heading.

**Rationale:**
The first version said things the code does not do. A reader who trusted it would prepare or revert a release wrongly.

**References:**
- docs/superpowers/plans/2026-12-25-dependency-updates.md: Task 4
- TODO.md: Dependency updates that merge by themselves

## [2026-12-25 22:19] Commit Summary

**Change Type:** Docs
**Scope:** dependency updates

**Summary:**
`CONTRIBUTING.md` says how Dependabot's updates merge and how releases come out of `develop` by themselves, with the steps that turn it on. `CLAUDE.md` and `AGENTS.md` name the rating and release scripts and the default branch. `TODO.md` no longer says the repository has no Dependabot.

**Rationale:**
Nothing is live until those steps are done, so the text says how it works once set up. The version lists name every file that holds each version, so that raising one is a checklist and not a search.

**References:**
- docs/superpowers/plans/2026-12-25-dependency-updates.md: Task 4
- TODO.md: Dependency updates that merge by themselves

## [2026-12-25 22:09] Commit Summary

**Change Type:** Fix
**Scope:** release automation

**Summary:**
A scheduled run of "Prepare release" now fails, with a link, when the open pull request should merge by itself and is more than 6 hours old.

**Rationale:**
A failed run is what tells someone. Its checks take well under 6 hours, and a release opened by one daily run is a day old at the next. One that waits for a person may wait as long as it likes.

**Bug Fix Context:**
A failed check or a conflict left an automatic release or level pull request open, and every later run ended green with "A release is already being prepared", so nothing more was released.

**References:**
- docs/superpowers/plans/2026-12-25-dependency-updates.md: Task 3
- TODO.md: Dependency updates that merge by themselves

## [2026-12-25 22:08] Commit Summary

**Change Type:** Fix
**Scope:** dependency updates

**Summary:**
The rules for pull requests, direct commits and migrations now also apply to what `main` has and `develop` has not.

**Rationale:**
The next release publishes that too. The "bring develop to main" merges there are `chore:`, so they count for nothing.

**Bug Fix Context:**
A hotfix merged without a new version is published by no run of "Publish release". With `develop` not moved to it, only what `develop` had since the last release was looked at, so the hotfix went out with the next automatic release.

**References:**
- docs/superpowers/plans/2026-12-25-dependency-updates.md: Task 3
- TODO.md: Dependency updates that merge by themselves

## [2026-12-25 22:06] Commit Summary

**Change Type:** Fix
**Scope:** dependency updates

**Summary:**
An update is now a pull request from `rgoshen/dependabot/...` titled `fix(deps)` or `build(deps)` whose every commit Dependabot wrote and GitHub committed. Anything else from such a branch is a person's work.

**Rationale:**
The branch's name says where a pull request came from, not what is on it. Whom a commit names is not proof, but the pull request was still merged, and this only decides whether it is released unasked. An update that a person had to add to now waits for another update, or for a release by hand.

**Bug Fix Context:**
A `feat:` from a branch a person named `dependabot/...`, or a `fix(deps)` pull request with a person's commit added, was released as an update.

**References:**
- docs/superpowers/plans/2026-12-25-dependency-updates.md: Task 3
- TODO.md: Dependency updates that merge by themselves

## [2026-12-25 22:05] Commit Summary

**Change Type:** Fix
**Scope:** dependency updates

**Summary:**
A commit on develop's own line that does not have two parents is a person's work, whatever its message says.

**Rationale:**
An automatic release must hold nothing that a person has not been asked about.

**Bug Fix Context:**
`git cherry-pick -m 1` leaves a commit with one parent and the message of a pull request merge. It was not read as a merged pull request, nor as a commit pushed directly, so a `feat:` of that kind went out with the next update.

**References:**
- docs/superpowers/plans/2026-12-25-dependency-updates.md: Task 3
- TODO.md: Dependency updates that merge by themselves

## [2026-12-25 21:58] Commit Summary

**Change Type:** Feature
**Scope:** release automation

**Summary:**
Entry for f08f578, which was committed without one. "Prepare release" also runs once a day. It does what `decide_release.py` says, and opens the pull request with the GitHub App, in a job that only calls `gh`. A release of updates and bringing `main` level merge by themselves. "Publish release" also moves `develop` to `main` when nothing was published, and then opens no pull request if it can't.

**Rationale:**
The App's pull request starts CI, and its merge starts "Publish release". A failed scheduled run is the only thing that tells anyone, so a release branch with no open pull request, or one that says it merges by itself and was not set to, fails each run instead of ending it quietly. The built-in token can't be given the `workflows` permission, so the branch it pushes has develop's workflows and no others; whether GitHub accepts that is only known from a real run. It needs the `automation` environment and the settings of Task 5.

**References:**
- docs/superpowers/plans/2026-12-25-dependency-updates.md: Task 3
- TODO.md: Dependency updates that merge by themselves

## [2026-12-25 21:50] Commit Summary

**Change Type:** Refactor
**Scope:** tests

**Summary:**
Reading a workflow's jobs and running one of their steps with a stand-in program are now in `tests/workflows.py`. No assertion changed.

**Rationale:**
The tests of the release workflows need the same.

**References:**
- docs/superpowers/plans/2026-12-25-dependency-updates.md: Task 3
- TODO.md: Dependency updates that merge by themselves

## [2026-12-25 21:44] Commit Summary

**Change Type:** Feature
**Scope:** dependency updates

**Summary:**
`decide_release.py` says what `develop` needs: `release`, `wait`, `level` or `nothing`, from the merge commits since the last release.

**Rationale:**
It can lead to a release that nobody looks at, so what it does not know is left to a person: a title that is not a Conventional Commit, a commit on develop's own line that no pull request made, a fork's `dependabot/` branch and a new migration. A breaking change waits even in an update, as the design says. It also stops while `main`'s version has no tag, as any merge into `main` would then publish it.

**References:**
- docs/superpowers/plans/2026-12-25-dependency-updates.md: Task 3
- TODO.md: Dependency updates that merge by themselves

## [2026-12-25 21:36] Commit Summary

**Change Type:** Refactor
**Scope:** release scripts

**Summary:**
The two checks of the last release are now `prepare_release.last_release()`, and the Git helpers of its tests are in `tests/git_repo.py`. Nothing behaves differently.

**Rationale:**
The script that decides each day what `develop` needs uses both.

**References:**
- docs/superpowers/plans/2026-12-25-dependency-updates.md: Task 3
- TODO.md: Dependency updates that merge by themselves

## [2026-12-25 21:26] Commit Summary

**Change Type:** Fix
**Scope:** dependency updates

**Summary:**
A commit merges by itself only if `web-flow` committed it. Each step of the rating has its own time limit, and the merge job runs whenever the rating was not skipped.

**Rationale:**
An update that should wait must not merge, so both cases now end in "wait".

**Bug Fix Context:**
GitHub verifies a signature against the committer, so a commit of Dependabot's that a person amended and signed still had Dependabot as author and showed as verified. A job over its time limit is cancelled, not failed, so a hung rating would have left auto-merge on.

**References:**
- docs/superpowers/plans/2026-12-25-dependency-updates.md: Task 2
- TODO.md: Dependency updates that merge by themselves

## [2026-12-25 21:16] Commit Summary

**Change Type:** Feature
**Scope:** dependency updates

**Summary:**
"Dependency updates" workflow: it rates each of Dependabot's pull requests to `develop`, retitles it, and turns on auto-merge for what may merge. For the rest it turns auto-merge off, also when the rating failed.

**Rationale:**
The job with the GitHub App's key checks out nothing and only calls `gh`; the script is the default branch's. The tests run the two `run` blocks against a stand-in `gh`, as they are the part that merges. It needs the `automation` environment and the settings of Task 5, and `develop` must require the CI checks first: auto-merge waits only for required ones.

**References:**
- docs/superpowers/plans/2026-12-25-dependency-updates.md: Task 2
- TODO.md: Dependency updates that merge by themselves

## [2026-12-25 21:14] Commit Summary

**Change Type:** Feature
**Scope:** dependency updates

**Summary:**
`rate_update.py` says whether one of Dependabot's pull requests may merge by itself, what to title it and why. Only one signed commit of Dependabot's with minor and patch updates, or a new digest of the same image tag, may; Node, pnpm, uv, `actions/checkout` and the App's token action wait for a person.

**Rationale:**
It is the gate of the feature, so whatever it can't rate waits, and every rule has a test. The title is made from the metadata alone, as a security fix's own title may have no type. Standard library only, for the runner's Python.

**References:**
- docs/superpowers/plans/2026-12-25-dependency-updates.md: Task 2
- TODO.md: Dependency updates that merge by themselves

## [2026-12-25 21:09] Commit Summary

**Change Type:** Feature
**Scope:** dependency updates

**Summary:**
Dependabot's settings: weekly pull requests to `develop` for Python, the web app, the image and the Actions, none of a version less than a week old. The branch check lets `dependabot/...` into `develop`, never into `main`.

**Rationale:**
Only minor and patch updates are grouped, so a major one comes alone for a person to read. The tests read the file with regular expressions, as PyYAML is not worth a dependency.

**References:**
- docs/superpowers/plans/2026-12-25-dependency-updates.md: Task 1
- TODO.md: Dependency updates that merge by themselves

## [2026-12-25 21:08] Commit Summary

**Change Type:** Docs
**Scope:** dependency updates

**Summary:**
Updates of `actions/checkout` wait for a person too.

**Rationale:**
"Publish release" gives it the deploy key that may push to `develop`, so a bad version could take the key.

**References:**
- docs/superpowers/plans/2026-12-25-dependency-updates.md: Task 2

## [2026-12-25 21:08] Commit Summary

**Change Type:** Docs
**Scope:** dependency updates

**Summary:**
The plan for dependency updates, in five tasks. The last one, on GitHub, needs Rick at each step.

**Rationale:**
The scripts decide and the workflows only act, so that every rule has a test. Jobs with the App's key check out no code.

**References:**
- docs/superpowers/plans/2026-12-25-dependency-updates.md
- TODO.md: Dependency updates that merge by themselves

## [2026-12-25 21:04] Commit Summary

**Change Type:** Docs
**Scope:** dependency updates

**Summary:**
The design is approved, with two rules of Rick's: no version is proposed before it is 7 days old, and a person always merges a major one.

**Rationale:**
Security fixes stay the exception to the 7 days, as Rick chose earlier. A major one still waits for a person.

**References:**
- docs/superpowers/specs/2026-12-25-dependency-updates-design.md

## [2026-12-25 21:02] Commit Summary

**Change Type:** Docs
**Scope:** dependency updates

**Summary:**
A design for Dependabot updates that merge by themselves, bring `main` level and are released when people would notice them.

**Rationale:**
Rick chose that a release waits when `develop` has other unreleased work, and that `develop` becomes the default branch, as security fixes only go there.

**References:**
- docs/superpowers/specs/2026-12-25-dependency-updates-design.md

## [2026-12-25 20:10] Commit Summary

**Change Type:** Docs
**Scope:** coding agents

**Summary:**
`AGENTS.md` gives coding agents other than Claude Code the instructions of `CLAUDE.md`, and a test keeps the two the same. Both now say that `develop` has two rulesets.

**Rationale:**
An older copy that was never committed had already gone out of date, so a test checks it. A link would need no test, but Rick chose a copy.

**References:**
- TODO.md: AGENTS.md for other coding agents

## [2026-12-25 19:37] Commit Summary

**Change Type:** Fix
**Scope:** releases

**Summary:**
"Publish release" moves `develop` to the release in a job of its own, and opens the pull request only if that can't be done. `CONTRIBUTING.md` says how to set up the key.

**Rationale:**
The key is in an environment that only runs on `main` can use, and in a job apart from the one that makes the release. Two rulesets for `develop` let the key add commits but not rewrite or delete the branch. Without the key, releases work as before.

**References:**
- TODO.md: develop is ahead of main after every release

## [2026-12-25 19:37] Commit Summary

**Change Type:** Fix
**Scope:** releases

**Summary:**
A script moves `develop` to a published release when `develop` has nothing newer. It says so when it can't, so that a pull request can be opened instead.

**Rationale:**
A merge always makes a commit that the other branch doesn't have, so only a plain push can leave both branches the same. It is never forced, so work that was just merged can't be lost.

**References:**
- TODO.md: develop is ahead of main after every release

## [2026-12-25 17:38] Commit Summary

**Change Type:** Docs
**Scope:** releases

**Summary:**
The release automation goes to `main` now, so 0.2.0 no longer has to be prepared by hand, and the documents don't say so any more.

**Rationale:**
GitHub offers a workflow to run by hand only from the default branch. The version stays 0.1.0, which has its tag, so merging this publishes nothing.

**References:**
- TODO.md: Automate releases and enforce branch names

## [2026-12-25 17:12] Commit Summary

**Change Type:** Fix
**Scope:** releases

**Summary:**
Fixes from the review of the release automation. A `!` counts for every type of title. A version that was never published stops the next release from being prepared, and so does an open release branch. Titles can't hold `<` or `@` outside backticks. A fork publishes nothing. `CONTRIBUTING.md` says how to set it up, how to prepare 0.2.0, and what to do when publishing fails.

**Rationale:**
GitHub offers a workflow to run by hand only once it is on the default branch, so 0.2.0 is prepared with the script. Changing the default branch to `develop` would avoid that, but visitors would then see unreleased documents.

**References:**
- TODO.md: Automate releases and enforce branch names

## [2026-12-25 17:04] Commit Summary

**Change Type:** Feature
**Scope:** releases

**Summary:**
A workflow works out the next version and its changelog from pull request titles, and opens the release pull request. Merging that publishes the image, the tag and the release on GitHub, and opens the pull request that brings it back to `develop`. A check refuses titles that would not fit the changelog.

**Rationale:**
git-cliff does the working out, and a tested script fills in the places that hold the version. release-please does the same in one piece, but expects to release from the branch it reads, which doesn't fit `develop` and `main`. The tag is now made after the image has passed, so a failed scan no longer uses up a version.

**References:**
- TODO.md: Automate releases and enforce branch names

## [2026-12-25 16:39] Commit Summary

**Change Type:** Feature
**Scope:** CI

**Summary:**
Every pull request gets a check of its branch's name. One to `main` must come from `release/X.Y.Z` or `hotfix/X.Y.Z`. Any other may also come from `feature/` or `bugfix/` and a short name. `CONTRIBUTING.md` lists them.

**Rationale:**
GitHub's own rules for branch names need a paid organization, so it is a check that the rulesets can require. It is a script with tests, apart from `ci.yml`, because it must also run when only the branch it goes to is changed.

**References:**
- TODO.md: Automate releases and enforce branch names

## [2026-12-25 16:30] Commit Summary

**Change Type:** Docs
**Scope:** release 0.1.0

**Summary:**
The changelog gives 0.1.0 its date, and the known security faults were looked at again: none has changed, and none has a fix to take.

**Rationale:**
The number was already in place, so the release changes no code.

**References:**
- TODO.md: Version numbers and releases

## [2026-12-25 15:55] Commit Summary

**Change Type:** Feature
**Scope:** licence

**Summary:**
Tankobox is under the GNU Affero General Public License, version 3. The licence is in `LICENSE`, the package, the image and its label, the README and the contributing guide, and a test keeps them equal. The foot of the home page links to the source code.

**Rationale:**
Rick chose it on 2026-12-25 over Apache-2.0 and MIT: a changed version must stay open, even one only run as a service, and the planned converter needs PyMuPDF, which has the same licence. `-only` is what was chosen; allowing later versions can still be added. The licence asks for a link to the source from an app used over a network.

**References:**
- TODO.md: Get ready for the first official release

## [2026-12-25 15:55] Commit Summary

**Change Type:** Docs
**Scope:** README, user guide, contributing

**Summary:**
The README is rewritten for the first official release: badges, contents, features, an install from the published image, settings, limits, a roadmap from the epics, and how to report a security problem. The longer instructions move to `docs/user-guide.md`, with new parts on updating a published image, checking its signature and building it yourself. `CONTRIBUTING.md` says how to report a bug and send a pull request, and `SECURITY.md` how to report a security problem. The compose example names the published image, and a test holds it to the current version.

**Rationale:**
The README had grown to 261 lines, most of it for people who already run Tankobox. The example names a full version, not `latest`, because a new version may upgrade the database, with no way back but a backup.

**References:**
- TODO.md: Get ready for the first official release

## [2026-12-25 15:54] Commit Summary

**Change Type:** Feature
**Scope:** publishing the image

**Summary:**
Pushing a release's tag builds the image for Intel/AMD and ARM, pushes both without a tag to GitHub's container registry, pulls them back and runs the container test and a security scan on each, then joins them under the tag for the version, signs the result, and points the minor version and `latest` at it. The release steps say how to wait for it, make the first package public and check it.

**Rationale:**
What people pull is exactly what was tested, and `latest` moves only once it is signed. A version that is published is never replaced: building again gives a different image, as Debian's packages change. It is built without CI's cached layers, so that it has Debian's current packages. The tag must match `pyproject.toml` and be on `main`.

**References:**
- TODO.md: Get ready for the first official release

## [2026-12-25 13:54] Commit Summary

**Change Type:** Docs
**Scope:** releases

**Summary:**
`CHANGELOG.md` for people who run Tankobox, with what 0.1.0 does, the steps of a release in `CONTRIBUTING.md`, and in the README where to see the version. A test checks that the changelog has a section for the current version, after an Unreleased one.

**Rationale:**
The changelog is written by hand, in words for the people running the app, so each pull request that changes something for them adds its line. The release steps go through pull requests, into `main` and back into `develop`, as nothing is committed to either directly.

**References:**
- TODO.md: Version numbers and releases

## [2026-12-25 13:50] Commit Summary

**Change Type:** Refactor
**Scope:** version

**Summary:**
The version is written for `pyproject.toml`, `uv.lock` and the Dockerfile's default only, and a test keeps them equal. `web/package.json` has none. The container test checks the image's label, and CI, the container test and the browser tests no longer pass the version to the build.

**Rationale:**
`docker compose up --build` passes no build arguments, so its images were labelled `unknown`. With nothing passed in CI either, what is tested is the image as people build it.

**References:**
- TODO.md: Version numbers and releases

## [2026-12-25 13:50] Commit Summary

**Change Type:** Feature
**Scope:** version

**Summary:**
A signed-in `GET /api/about` gives the version, and the foot of the home page shows it. It shows nothing while it loads or if the request fails.

**Rationale:**
The number is the one the app is already built with, from `pyproject.toml`. The route needs sign-in, so a visitor does not learn the version. There is no settings page, so the home page is where it goes.

**References:**
- TODO.md: Version numbers and releases

## [2026-12-25 12:58] Commit Summary

**Change Type:** Fix
**Scope:** title sort

**Summary:**
A volume is sorted by all it says before the number is looked at, and files that differ only by extension sort by it. The rules move from migration 0011, now empty, to 0012, which works every title key out again.

**Rationale:**
The file's name is compared without its extension first, and whole after that: as a dot sorts after a space, the whole name alone would put "Saga 2.cbz" before "Saga.cbz". 0011 is kept, empty, and not changed in place, as the trial's database has already run it and would have kept its old keys.

**Bug Fix Context (if applicable):**
Both numbers came before either text, so "Annual 2" number 1 sorted before "Annual 1" number 2. "same.cbz" and "same.pdf" had one key and were ordered by id.

**References:**
- TODO.md: Title and Series columns, and sort indicators
- PR 75, review comments

## [2026-12-24 13:15] Commit Summary

**Change Type:** Fix
**Scope:** title sort

**Summary:**
Volumes and numbers that read the same as numbers, or not at all, are now ordered by their text before the file's name, in the scanner's rule and in migration 0011. A comment reflowed.

**Rationale:**
0011 has not been run outside tests, so it is changed rather than followed by another.

**Bug Fix Context (if applicable):**
"Annual 1" and "Annual 2", or "1A" and "1B", tied, so the file's name alone ordered them.

**References:**
- TODO.md: Title and Series columns, and sort indicators

## [2026-12-24 12:53] Commit Summary

**Change Type:** Fix
**Scope:** title sort

**Summary:**
A sort by title follows the title that is shown: a comic's own, or else its series with volume and number, or else its file's name. Migration 0011 works the stored keys out again for every comic, missing ones too (0.12 s for 20,000 on the development machine).

**Rationale:**
The key is one string: the series, then volume and number in a form that sorts as numbers do, then the file's name to part those alike. The file's name keeps the series order of comics with no number as it was.

**Bug Fix Context (if applicable):**
A comic without a title of its own is shown by its series and was sorted by its file's name, so a file named late in the alphabet sorted late under a series that begins with A.

**References:**
- TODO.md: Title and Series columns, and sort indicators

## [2026-12-25 00:32] Commit Summary

**Change Type:** Fix
**Scope:** library page

**Summary:**
A new order's list takes a row's focus only where nothing else has it.

**Rationale:**
As the headers do.

**Bug Fix Context (if applicable):**
The row left by a failed sort was remembered, so a later search's list took the focus from the search box.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-25 00:31] Commit Summary

**Change Type:** Fix
**Scope:** list sorting

**Summary:**
Tests two different headers pressed before a redraw, and that Try again asks for the same sort and brings the headers back.

**Rationale:**
Both already work; nothing covered them.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-25 00:29] Commit Summary

**Change Type:** Fix
**Scope:** virtual grid

**Summary:**
Only a comic's link is given the focus again after the rows are made anew; a header keeps its own.

**Rationale:**
A header is not among the rows that are made again.

**Bug Fix Context (if applicable):**
Any focus inside the grid was moved to the comic with the tab stop when the width changed the rows' height.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-24 12:50] Commit Summary

**Change Type:** Fix
**Scope:** web list and sorting

**Summary:**
While a list is sorted anew, its last rows and headers stay on screen, marked busy. A second press works from what the first asked for. A header that a narrower window drops hands its focus to the title's. "All series" keeps the sorts. A narrow header keeps room for a place number only while there are several sorts.

**Rationale:**
The new order is a new list to fetch, so the whole list gave way to "Loading…" and a second quick press was lost. `useQueries` gives no previous data to `placeholderData`, so the last answer is kept by the list's own hook, for a change of order only.

**Bug Fix Context (if applicable):**
The header pressed was taken off the page with the list, and the next press landed on nothing.

**References:**
- TODO.md: Title and Series columns, and sort indicators

## [2026-12-25 00:35] Commit Summary

**Change Type:** Fix
**Scope:** list

**Summary:**
A series' name keeps the smaller of its own width and 4em before the volume and number give way, as flex layout measures it.

**Rationale:**
No width is guessed from the number of letters.

**Bug Fix Context (if applicable):**
A ch a letter reserved more than narrow letters take, cutting the number while room stood unused.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-24 12:23] Commit Summary

**Change Type:** Fix
**Scope:** tests

**Summary:**
One long line of the browser tests' comic maker, wrapped as ruff asks.

**Rationale:**
The commit that added it did not run ruff, and CI would have failed on it.

**Bug Fix Context (if applicable):**
Formatting only.

**References:**
- TODO.md: Title and Series columns, and sort indicators

## [2026-12-24 12:23] Commit Summary

**Change Type:** Docs
**Scope:** docs

**Summary:**
The list's screenshot taken again, with invented comics: two sorts with their numbers.

**Rationale:**
The list's columns, indicators and toolbar have changed since the last one.

**Bug Fix Context (if applicable):**
None.

**References:**
- TODO.md: Title and Series columns, and sort indicators

## [2026-12-24 12:10] Commit Summary

**Change Type:** Fix
**Scope:** web

**Summary:**
A very long volume and number is cut, with an ellipsis, once the name before it is down to about four ems (or its own length, if short). A cut name in a right-to-left script loses its end.

**Rationale:**
The number is capped at the box's width less that least, in the style sheet, so it gives way only then, and an ordinary number is never cut where both fit. The name's own length in `ch` stands in for its width.

**Bug Fix Context (if applicable):**
The numbers could not shrink at all, so long ones pushed the name out and were then cut off with no ellipsis.

**References:**
- TODO.md: Title and Series columns, and sort indicators

## [2026-12-24 12:07] Commit Summary

**Change Type:** Fix
**Scope:** api

**Summary:**
After several sorts, what ties is by series (none last), volume, number and title, leaving out what is sorted by already, then id. Several sorts need an order each. The port says `matching` needs at least one sort.

**Rationale:**
Found in review. A missing order among several would have listed comics the wrong way round without a word. One sort, and every older request, is as before. A test reads the statement's ORDER BY, as SQLite happens to give ties by id and so paging alone would not show a missing tiebreak.

**Bug Fix Context (if applicable):**
Without the series in the tail, two date sorts mixed the series of all the comics never read.

**References:**
- TODO.md: Title and Series columns, and sort indicators

## [2026-12-24 12:00] Commit Summary

**Change Type:** Fix
**Scope:** web

**Summary:**
With several sorts, the app sends the order of each, even the usual ones.

**Rationale:**
The server is to refuse several sorts whose orders don't match them in number, so that a wrong direction can't pass unnoticed. A test now checks the offset from UTC in a zone ahead of it.

**Bug Fix Context (if applicable):**
None.

**References:**
- TODO.md: Title and Series columns, and sort indicators

## [2026-12-25 00:27] Commit Summary

**Change Type:** Fix
**Scope:** list sorting

**Summary:**
Where a list could not be had, the boxes that sort are shown, so another sort can be chosen; they go once a list is back.

**Rationale:**
The same boxes as where a header has no room.

**Bug Fix Context (if applicable):**
The headers went with the list and the boxes were hidden, leaving only the same sort to try again.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-24 11:59] Commit Summary

**Change Type:** Feature
**Scope:** web

**Summary:**
In the list, "Sort by" and "Order" are there only while a column that sorts has no header for lack of room. Covers always have them. A box that goes with the focus on it hands it to the View box.

**Rationale:**
Asked for by the owner. The width that counts is the one where the first such column goes, which depends on the text's size and font, so the page measures it rather than using a fixed breakpoint. The column model and its ruler moved to `components/listColumns.tsx`, so that the toolbar and the list go by one set of measures, known before the first paint.

**Bug Fix Context (if applicable):**
None.

**References:**
- TODO.md: Title and Series columns, and sort indicators

## [2026-12-24 11:53] Commit Summary

**Change Type:** Feature
**Scope:** web

**Summary:**
Each press on a column header goes ascending, descending, unsorted, and several columns sort at once, numbered in the order they were pressed. The sorts are in the page's address. With none, the list is in the library's own order, and "Sort by" says so.

**Rationale:**
Asked for by the owner. `sort` and `order` in the address are lists with commas, so that older addresses read as they did. Only the main sort's header has `aria-sort`, as ARIA cannot say levels of sort; the others say their state and place in their buttons, and a press is announced once.

**Bug Fix Context (if applicable):**
None.

**References:**
- TODO.md: Title and Series columns, and sort indicators

## [2026-12-24 11:48] Commit Summary

**Change Type:** Fix
**Scope:** web

**Summary:**
In the list, a long series name is cut and the volume and number after it are not. The title and the line under it can be read in full under the pointer, the series cell offers the link's menu, and the solid sort triangle is larger and in the middle of its box.

**Rationale:**
Found in review of the Title and Series columns. The series cell lost the span that lay over the link; the link carries the hover text instead, so that both the menu and the text are had.

**Bug Fix Context (if applicable):**
One ellipsis at the end of the whole name took the number first, so comics of a long series looked alike. The link's cover of the row lay over the spans that had the hover text.

**References:**
- TODO.md: Title and Series columns, and sort indicators

## [2026-12-24 11:23] Commit Summary

**Change Type:** Feature
**Scope:** api

**Summary:**
The comics route takes several sorts in order: `sort` and `order` may repeat, the n-th of one going with the n-th of the other, and `utc_offset` says whose days dates are compared by. A sort that another follows ties comics of one series or one day; the last compares as before, and what still ties is by volume, number, title and id.

**Rationale:**
Asked for by the owner. Old requests are the case of one sort and give what they gave. Repeating the two parameters keeps their types in the schema, where a combined `name:direction` would have made them text.

**Bug Fix Context (if applicable):**
None.

**References:**
- TODO.md: Title and Series columns, and sort indicators

## [2026-12-25 00:34] Commit Summary

**Change Type:** Docs
**Scope:** list

**Summary:**
A comment no longer calls a narrow row two lines.

**Rationale:**
The row is the comic's two lines with the status and date under them.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-24 11:01] Commit Summary

**Change Type:** Feature
**Scope:** web

**Summary:**
The list has Title and Series as columns of their own. Each header that sorts shows two outlined triangles, or the one solid triangle of its way, drawn as SVG. The status column is measured, and a phone's row is as tall as its title, series, status and date need.

**Rationale:**
Asked for by the owner. The series is under the title only where it has no column. The indicator is its own component, so that a place among several sorts can join it.

**Bug Fix Context (if applicable):**
"Unreadable: it can't be opened" was cut with wider letter spacing, its column being a fixed width. On a phone sorted by a date, a comic with its own title could run into the next row: the height allowed for the date wrapping, not for it stacking under the status.

**References:**
- TODO.md: Title and Series columns, and sort indicators

## [2026-12-25 02:06] Commit Summary

**Change Type:** Docs
**Scope:** architecture

**Summary:**
Removes a sentence saying that a late end is dated when it arrives.

**Rationale:**
What is stored for a late report is dated when its place was reached.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-25 00:26] Commit Summary

**Change Type:** Fix
**Scope:** list sorting

**Summary:**
The header pressed also takes the focus from the page's heading, where Try again leaves it.

**Rationale:**
Focus anywhere else is still left alone.

**Bug Fix Context (if applicable):**
The header took the focus back only from the body, so not after a failed sort was tried again.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-23 22:51] Commit Summary

**Change Type:** Fix
**Scope:** web

**Summary:**
The list measures the widest text of each column in the page's own font and widens a column that needs it. A narrow row is taller where a date and its label can't share a line, and a narrow header's labels wrap with their arrows.

**Rationale:**
Found in CI. The browser test also runs with the letter and word spacing of WCAG 1.4.12, so that it does not depend on a machine's fonts.

**Bug Fix Context (if applicable):**
Columns were fixed widths that fitted this Mac's font; DejaVu Sans on the CI runner is wider, and dates and two headers were cut.

**References:**
- TODO.md: Two browser tests that fail on Linux

## [2026-12-23 22:29] Commit Summary

**Change Type:** Fix
**Scope:** e2e

**Summary:**
The scroll place test waits for the frame that delivers a scroll before it reloads.

**Rationale:**
Found in CI. What it asserts is unchanged, and it still fails without the fix it was written for.

**Bug Fix Context (if applicable):**
scrollY moves at once, the scroll event with the next frame; Linux's WebKit reloaded in between, so the page had not been told.

**References:**
- TODO.md: Two browser tests that fail on Linux

## [2026-12-23 22:09] Commit Summary

**Change Type:** Docs
**Scope:** architecture

**Summary:**
An unsent end goes as the tab closes; one sent late is dated when it arrives; an end after marking unread.

**Rationale:**
The old sentence said any unsent end is lost when the tab closes.

**References:**
- TODO.md: The review of the reading rules

## [2026-12-23 22:09] Commit Summary

**Change Type:** Refactor
**Scope:** application

**Summary:**
The call that decides progress is type checked again.

**Rationale:**
Keyword arguments typed as Any hid mistakes from mypy.

**References:**
- TODO.md: The review of the reading rules

## [2026-12-23 22:09] Commit Summary

**Change Type:** Test
**Scope:** reader

**Summary:**
A test that a place newer than an owed end, where that end made the first record, is still saved.

**Rationale:**
The change it covers is lower in the stack; the case stays tested.

**References:**
- TODO.md: The review of the reading rules

## [2026-12-23 22:09] Commit Summary

**Change Type:** Fix
**Scope:** reader

**Summary:**
Turning on from page 1, after the end has been seen, starts a new reading, also after a reload.

**Rationale:**
Found in review. Only a step from the first page counts, so that looking back, or jumping to the last page, adds nothing.

**Bug Fix Context (if applicable):**
A reading was one opening of the reader, so a reader left open never counted another read.

**References:**
- TODO.md: The review of the reading rules

## [2026-12-23 21:57] Commit Summary

**Change Type:** Docs
**Scope:** docs

**Summary:**
A new picture of the list, with invented comics.

**Rationale:**
The old one showed the two sorts as one heading.

**References:**
- TODO.md: The review of the list

## [2026-12-23 21:57] Commit Summary

**Change Type:** Fix
**Scope:** e2e

**Summary:**
Paging shows every comic whole, and at five widths with long dates no status, date or header is cut.

**Rationale:**
Only a laid-out page shows these.

**References:**
- TODO.md: The review of the list

## [2026-12-23 21:57] Commit Summary

**Change Type:** Fix
**Scope:** web

**Summary:**
The first header reads Title / Series, and says which sorts the list. Page Down and Up skip no comic. A slow sort leaves the focus where the person put it. No status is cut at 320 px, date columns are wider, and no header outline is clipped.

**Rationale:**
Found in review. A narrow row puts the date under the status only when both don't fit. This also corrects the TODO item named in the entry for the read counts, which belongs to the covers.

**Bug Fix Context (if applicable):**
A page counted the rows the sticky header covers; narrow rows clamped the status to two lines; the focus was taken back without looking where it was.

**References:**
- TODO.md: The review of the list

## [2026-12-23 21:48] Commit Summary

**Change Type:** Fix
**Scope:** web

**Summary:**
A reload or Back no longer jumps past the heading and search box.

**Rationale:**
The very top is remembered as such, as what is above the grid can differ on the way back.

**Bug Fix Context (if applicable):**
The default place meant just above the grid, and was stored without any scroll, so restoring it scrolled there.

**References:**
- TODO.md: A list that was never scrolled stays at the top

## [2026-12-23 21:12] Commit Summary

**Change Type:** Docs
**Scope:** docs

**Summary:**
New pictures of the covers, the list and a comic's page, with invented comics.

**Rationale:**
The old ones showed the word Read under covers and a list without headers.

**References:**
- TODO.md: Status on the covers

## [2026-12-23 21:12] Commit Summary

**Change Type:** Feature
**Scope:** e2e

**Summary:**
All three icons, at a wide and a phone width, in a set of four-page comics.

**Rationale:**
Only a browser that draws shows where the icon sits.

**References:**
- TODO.md: Status on the covers

## [2026-12-23 21:12] Commit Summary

**Change Type:** Feature
**Scope:** web

**Summary:**
An icon in the cover's corner says unread, how far read, or read and how often. The word Read under the cover goes; the page reached stays.

**Rationale:**
The owner asked for it. The three shapes differ, so nothing rests on colour, and a screen reader hears each status once.

**References:**
- TODO.md: Status on the covers

## [2026-12-23 21:01] Commit Summary

**Change Type:** Feature
**Scope:** browse

**Summary:**
A listed comic carries its read count.

**Rationale:**
Covers show it. One grouped query for the whole page of comics, so the number of queries stays fixed.

**References:**
- TODO.md: Status on the covers

## [2026-12-25 12:05] Commit Summary

**Change Type:** Fix
**Scope:** list sorting

**Summary:**
Try again takes the focus for each failure, also where a second one follows so quickly that nothing was drawn between.

**Rationale:**
The effect follows the error instead of the first drawing. It leaves out what else changes, as trying again would otherwise move the focus to a button about to go.

**Bug Fix Context (if applicable):**
The button stayed in place through a quick second failure, so its effect did not run and the focus stayed on the heading. CI met this in WebKit.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-25 00:21] Commit Summary

**Change Type:** Fix
**Scope:** list

**Summary:**
The browser spec checks that the status and date are on one line under the comic, and where the focus goes when a sort fails; comments that called a narrow row two lines are corrected.

**Rationale:**
A row's height alone did not show where its parts were.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-25 00:20] Commit Summary

**Change Type:** Fix
**Scope:** list sorting

**Summary:**
Where a sort's request fails and the focus went with the list, Try again takes it, and again after a second failure. Focus gone elsewhere is left there.

**Rationale:**
The rows are not kept under headers that would claim an order they are not in.

**Bug Fix Context (if applicable):**
The header pressed was removed with the list, leaving the focus on the body.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-23 20:55] Commit Summary

**Change Type:** Fix
**Scope:** web

**Summary:**
On two lines, the sorted date is labelled.

**Rationale:**
The header alone did not say it beside the date.

**Bug Fix Context (if applicable):**
The narrow layout showed a bare date; the label is now written before it.

**References:**
- TODO.md: The list as a table

## [2026-12-23 20:54] Commit Summary

**Change Type:** Feature
**Scope:** e2e

**Summary:**
The header stays in view and no focused row hides under it, a whole row opens its comic, and the list fits a phone. The list is in the accessibility check.

**Rationale:**
A test DOM has no layout, so only a browser can show these.

**References:**
- TODO.md: The list as a table

## [2026-12-23 20:54] Commit Summary

**Change Type:** Feature
**Scope:** web

**Summary:**
The list is a table: title and series, pages, status, when the status changed, when last read and date added. The header stays at the top of the window and sorts the list or turns the order round. Narrow windows drop columns, never the sorted one. The filter names missing and unreadable comics as comics.

**Rationale:**
The list shows what it is sorted by. A row stays one link, so it opens as before, in a new tab too.

**References:**
- TODO.md: The list as a table

## [2026-12-25 01:51] Commit Summary

**Change Type:** Docs
**Scope:** architecture

**Summary:**
Says that an old place gives way to a newer reading, and how what is stored is dated.

**Rationale:**
The rule is the server's and is not evident from one request.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-25 01:51] Commit Summary

**Change Type:** Fix
**Scope:** web reader

**Summary:**
An end sent for the history carries the reader's name.

**Rationale:**
A record it makes is then known for this reader's own, so its next save is not turned away as older than someone else's.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-23 20:41] Commit Summary

**Change Type:** Feature
**Scope:** e2e

**Summary:**
A browser test finishes a comic, reads it again and leaves by reloading at its end.

**Rationale:**
Shows in real browsers that the end saved as a page goes is counted once.

**References:**
- TODO.md: Reading again, and the read count

## [2026-12-23 20:38] Commit Summary

**Change Type:** Feature
**Scope:** web

**Summary:**
The reader names each reading, so that turning a page of a finished comic puts it in progress. A comic's page lists each time it was finished, newest first, with older ones folded away. An end that was not saved before something newer took its place is sent for the history. A finished comic is read again from its first page.

**Rationale:**
A reading lasts from opening the reader to closing it and survives a reload. The owed end goes apart from the saver's count, so it cannot make a newer place look late.

**References:**
- TODO.md: Reading again, and the read count

## [2026-12-25 02:05] Commit Summary

**Change Type:** Fix
**Scope:** reading progress

**Summary:**
A status changed by a report with an age is dated when its place was reached, or keeps a later date it had.

**Rationale:**
A date never goes back, as with the last read.

**Bug Fix Context (if applicable):**
An old end arriving late moved the status date to its arrival.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-25 01:46] Commit Summary

**Change Type:** Fix
**Scope:** reading progress

**Summary:**
A comic marked unread while its reader is open is finished again when that reader reaches the end once more, without a second read.

**Rationale:**
The age of the place says it was reached after the mark; a repeat without one is still refused.

**Bug Fix Context (if applicable):**
The mark took the reader's name off the record, which the rule had required.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-25 01:45] Commit Summary

**Change Type:** Fix
**Scope:** reading progress

**Summary:**
An end that was overtaken still adds its read; a record a past report made stays under its reader's name; a read is dated when its end was reached.

**Rationale:**
An old place moves nothing, but what it says was finished happened.

**Bug Fix Context (if applicable):**
A refused old place took the read it told of with it.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-23 20:31] Commit Summary

**Change Type:** Feature
**Scope:** progress

**Summary:**
Each time a comic is finished is kept with its date (migration 0010, which gives each finished comic one read). A new reading that turns a page of a finished comic puts it in progress; reaching the end counts it again. Progress has a status, and a comic has its reads.

**Rationale:**
A reading is named by the client and counted once, so saves that are repeated or arrive out of order change nothing. Within the reading that finished it, a comic stays read, so looking back is not reading again. Progress and history are written in one transaction, and anything late or already left moves nothing.

**References:**
- TODO.md: Reading again, and the read count

## [2026-12-25 01:41] Commit Summary

**Change Type:** Fix
**Scope:** reading progress

**Summary:**
The time a comic's status changed is when the place that changed it was reached.

**Rationale:**
It now agrees with the date the progress is read at.

**Bug Fix Context (if applicable):**
A save that arrived late dated the change by its arrival.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-23 20:19] Commit Summary

**Change Type:** Feature
**Scope:** web app, library page

**Summary:**
"Status changed" is in the Sort by box, newest first.

**Rationale:**
The sorts by a time are named once, for their order and its labels.

**References:**
- TODO.md: Feature, When a comic's reading status last changed

## [2026-12-23 20:19] Commit Summary

**Change Type:** Feature
**Scope:** catalog, reading progress

**Summary:**
Saved progress carries when it last went between unread, in progress and read, set only by a report that changes which. Migration 0009 gives progress already saved the time it was last read. A listed comic carries this and the time it was added, and the list sorts by status_changed, newest first unless asked, with the comics that have none last.

**Rationale:**
Kept beside the progress and written by the same rule in one transaction, rather than derived: last_read_at moves with every page.

**References:**
- TODO.md: Feature, When a comic's reading status last changed

## [2026-12-25 00:23] Commit Summary

**Change Type:** Fix
**Scope:** copy box

**Summary:**
A repeated announcement ends in a no-break space, so it differs from the one before.

**Rationale:**
Emptying the region first may not be enough for VoiceOver to say the same words again; no screen reader was run.

**Bug Fix Context (if applicable):**
Two copies in a row set identical text.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-25 00:21] Commit Summary

**Change Type:** Fix
**Scope:** copy box

**Summary:**
Each copy button is named: log command, reset command, volume line, start command.

**Rationale:**
A screen reader lists buttons by name, without what is around them.

**Bug Fix Context (if applicable):**
The folder picker showed two buttons both named Copy.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-25 00:20] Commit Summary

**Change Type:** Fix
**Scope:** folder picker

**Summary:**
The compose line offered in the folder picker ends in :ro.

**Rationale:**
As compose.example.yml and the README have it.

**Bug Fix Context (if applicable):**
A pasted line mounted the comics writable.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-23 20:16] Commit Summary

**Change Type:** Fix
**Scope:** web app, commands

**Summary:**
The border is around the command and its button together, and the text stays clear of the button. The folder picker copies only the line that goes under volumes:, says where it goes, and gives "docker compose up -d" to copy instead of saying to restart. The compose example says that a second copy on one computer needs another container name.

**Rationale:**
Pasting a second volumes: key is refused by compose, and a restart does not apply a new mount.

**Bug Fix Context (if applicable):**
The copied lines began with volumes:, which a compose file copied from the example already has.

**References:**
- TODO.md: Feature, Commands you can read and copy

## [2026-12-23 20:06] Commit Summary

**Change Type:** Fix
**Scope:** compose example

**Summary:**
compose.example.yml sets container_name, so that "docker logs tankobox" and "docker exec -it tankobox ..." work from any folder. The container test checks it, and names its own copy apart. The README says what to do if a container has another name.

**Rationale:**
The commands can be copied straight from the app; compose would otherwise name the container after its folder.

**Bug Fix Context (if applicable):**
Following the README made a container named after its folder, such as tankobox-tankobox-1, so the commands the app shows failed with no such container.

**References:**
- TODO.md: Feature, Commands you can read and copy

## [2026-12-23 20:06] Commit Summary

**Change Type:** Feature
**Scope:** web app, commands

**Summary:**
One component for the two terminal commands and the compose lines: the text wraps, and a button copies it. Where there is no clipboard, as over plain HTTP, it copies the older way, and where that fails it selects the text and says which keys to press.

**Rationale:**
It says "Copied" only when the browser took the text: the older way counts only if it asked for what to copy.

**References:**
- TODO.md: Feature, Commands you can read and copy

## [2026-12-23 20:06] Commit Summary

**Change Type:** Fix
**Scope:** web app, setup and login

**Summary:**
The signed-in and setup queries hand TanStack Query's abort signal to the request.

**Rationale:**
As the folder and comic queries already do.

**Bug Fix Context (if applicable):**
Giving up a check ended the wait but left its request open.

**References:**
- TODO.md: Fix, Folder picker and leftover tabs, after review

## [2026-12-23 19:59] Commit Summary

**Change Type:** Fix
**Scope:** web app, setup and login

**Summary:**
A return that comes while a check is running is remembered, and checked once more when that one is done. A check that takes ten seconds is given up: its requests are cancelled and its answer is ignored.

**Rationale:**
Cancelling is needed as well as ignoring: TanStack Query hands a request that is still waiting to whoever asks next.

**Bug Fix Context (if applicable):**
A return during a check was dropped, so a slow check that began before another tab signed in left this tab behind, and one that never settled blocked every later one.

**References:**
- TODO.md: Fix, Folder picker and leftover tabs, after review

## [2026-12-23 19:54] Commit Summary

**Change Type:** Fix
**Scope:** folder picker

**Summary:**
Only the top folder is asked whether anything is mounted, and an entry there that can't be examined counts as something. At the top the picker says that comics can be in the folder itself, or, beside subfolders, when to choose one of them instead. The README gives the reason, and the design says a library can be the whole folder.

**Rationale:**
A scan still treats such an entry as before; this is only about whether something is there.

**Bug Fix Context (if applicable):**
Since 7855218, every listing asked about the top, so one mount whose stat failed (not connected, or stale) answered 422 for every folder.

**References:**
- TODO.md: Fix, Folder picker and leftover tabs, after review

## [2026-12-23 19:38] Commit Summary

**Change Type:** Fix
**Scope:** web app, setup and login

**Summary:**
A tab left on the setup or login page asks the server again when it is shown or gets the focus, and moves on if another tab has finished setup or signed in. The login page goes where it was to go.

**Rationale:**
TanStack Query's focus refetching listens only to the tab becoming visible, and stays off for the app, so these two pages listen for both themselves. Nothing is polled, and a failed request changes nothing.

**Bug Fix Context (if applicable):**
Both pages asked only when they were opened.

**References:**
- TODO.md: Fix, A leftover setup or login tab

## [2026-12-23 19:35] Commit Summary

**Change Type:** Fix
**Scope:** browser tests

**Summary:**
A test adds a library from twelve comics put straight into the folder mounted at `/libraries`. The test server can mount its comics somewhere other than `/libraries/comics`.

**Rationale:**
Every other test mounts a folder below `/libraries`, so none covered this.

**References:**
- TODO.md: Fix, The libraries folder itself as a library

## [2026-12-23 19:33] Commit Summary

**Change Type:** Fix
**Scope:** web app, adding a library

**Summary:**
The whole libraries folder can be chosen in the folder picker. The add form and the library's card name it in words, and offer "Library" as its name. The instructions appear only when there is nothing there, and say first to put comics in a folder already shared.

**Rationale:**
The server already took `""` as a library's path, but the picker never offered it. An empty shared folder can't be told from no shared folder, so both are covered.

**Bug Fix Context (if applicable):**
The "Use" button was disabled at the top folder.

**References:**
- TODO.md: Fix, The libraries folder itself as a library

## [2026-12-23 19:32] Commit Summary

**Change Type:** Fix
**Scope:** library folders

**Summary:**
The folder listing says something is mounted when the libraries folder holds anything a scan would look at, not only when it has subfolders. `LibraryFolders` gained `holds_anything`.

**Rationale:**
Comics put straight into the folder mounted at `/libraries` counted as nothing. Hidden names, system folders and links don't count, as a scan looks at none of them.

**Bug Fix Context (if applicable):**
`mounted` was worked out from the list of subfolders.

**References:**
- TODO.md: Fix, The libraries folder itself as a library

## [2026-12-23 10:00] Commit Summary

**Change Type:** Fix
**Scope:** browser tests

**Summary:**
The first-run test waits for the comic's page after Close before it reloads.

**Rationale:**
A reload sent before the page changed would reload the reader, which has no progress line, and fail now and then.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 18)

## [2026-12-23 10:00] Commit Summary

**Change Type:** Docs
**Scope:** README

**Summary:**
What removing a library does has a section of its own, out of "Scanning". The note on symbolic links says that the log tells how many were skipped.

**Rationale:**
Removing a library is not part of scanning, and the old sentence said nothing tells of skipped links, though the log does.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 18)

## [2026-12-25 09:00] Commit Summary

**Change Type:** Test
**Scope:** cover tests

**Summary:**
Covers removing an unused cover that may not be read.

**Rationale:**
Reading and removing a file need different permissions.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-25 09:00] Commit Summary

**Change Type:** Fix
**Scope:** covers

**Summary:**
Removing unused covers stops when the worker is stopping; the library-removal job is run again later.

**Rationale:**
There may be many to remove, and the worker is given little time to stop.

**Bug Fix Context (if applicable):**
The tidy-up ran to its end however long that took.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-25 09:00] Commit Summary

**Change Type:** Fix
**Scope:** covers

**Summary:**
Unused covers are removed through folders opened without following a link.

**Rationale:**
A check followed by a removal by path leaves a moment for a link to be put in the folder's place.

**Bug Fix Context (if applicable):**
A folder of covers swapped for a link after listing could lead the tidy-up to remove files elsewhere.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-23 09:59] Commit Summary

**Change Type:** Fix
**Scope:** covers

**Summary:**
After a finished scan, and after a library is removed (a `tidy_covers` job), covers and failure notes whose fingerprint no comic record has are deleted. Missing comics keep theirs. Only files named as a cover is, in the folder of their digest, are touched, and no link is followed. A folder of covers that can't be read is skipped with a warning.

**Rationale:**
Both run in the scan lane, so never beside a scan, which saves a cover before its record. The files are listed before the records are read, so a cover drawn meanwhile is not on the list. One removed too soon is drawn again when asked for. A failure is logged and the scan stands.

**Bug Fix Context:**
Nothing ever removed a cover, so replaced and removed comics left theirs behind.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 18)

## [2026-12-23 09:53] Commit Summary

**Change Type:** Fix
**Scope:** job queue

**Summary:**
After a finished scan, an offline one included, finished jobs beyond the newest five of each library and kind are deleted with their failed items, 100 to a transaction and at most 1,000 a scan, with 0.1 s between transactions; the next scan goes on. It stops when the worker is stopping. Queued and running jobs stay, and so do the 20 newest of all, which the live updates follow and among which new ids are counted.

**Rationale:**
A library's newest scan is always the newest finished job of its group, so "latest scans" never loses it. Pruning runs where jobs are made most often, needs no schedule of its own, and a failure is only logged. Without the gap and the limit, another write waited past the 5 s busy timeout while 50,000 jobs were removed.

**Bug Fix Context:**
Finished jobs were never removed, so the table grew with every scan and cover.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 18)

## [2026-12-23 09:37] Commit Summary

**Change Type:** Refactor
**Scope:** scan fuzz test

**Summary:**
`TANKOBOX_FUZZ_TRIALS` raises the number of random trials; CLAUDE.md says so. Without it the same 30 run.

**Rationale:**
30 trials are a smoke test for the rule they guard. The extra trials use new seeds, so a failure names one that can be run again with the same setting.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 18)

## [2026-12-23 09:36] Commit Summary

**Change Type:** Docs
**Scope:** comments

**Summary:**
Three comments no longer contradict the code: two said SQLite gives comic and library ids out again, which migration 0008 ended, and one named a plan task. CLAUDE.md's note on the page cache key says the same.

**Rationale:**
Caching by fingerprint is still needed because a comic keeps its id when its file is replaced.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 18)

## [2026-12-23 09:36] Commit Summary

**Change Type:** Fix
**Scope:** command line

**Summary:**
`reset-password` tells the database's owner, or root acting as the owner, that the folder can't be written, and to check that it isn't mounted read-only. Anyone else is still told to run it as the owner.

**Rationale:**
Root now checks access after becoming the owner too, so a read-only mount is named rather than met as a database error.

**Bug Fix Context:**
Any failed access check advised running as the owner, even when the owner was the one running it.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 18)

## [2026-12-23 09:35] Commit Summary

**Change Type:** Fix
**Scope:** file name parsing

**Summary:**
In a folder name, a hyphen or dash with spaces about it after a bare number is now a range only if the second number is larger: `Mob Psycho 100 - 3巻/Chapter 5.cbz` is series "Mob Psycho 100", volume 3, chapter 5, and `Naruto 11 - 20巻` is still a set. Ranges written tight, with a wave dash, or with volume words or 巻 on the near side are read as before.

**Rationale:**
A set's numbers rise, so falling ones are a title's number and a volume. Comparing them never turns a set into a wrong volume, which is worse than a missing one. The limit left is a title number smaller than the volume, as in `Kaiju No. 8 - 12巻`, which reads as it did before.

**Bug Fix Context:**
The set pattern took "100 - 3巻" for a range, so the series was "Mob Psycho" and the volume was dropped.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 18)

## [2026-12-23 09:34] Commit Summary

**Change Type:** Fix
**Scope:** reading progress

**Summary:**
`PUT /api/comics/{id}/progress` takes an optional `v`, the fingerprint of the file the page is in. If the comic has another file now it answers 409 `file_changed` and stores nothing. The reader sends it, and on that answer asks for the comic, so it reloads as for a changed page.

**Rationale:**
The check is made in the write transaction that stores, so a scan can't change the file between the two. Without `v` the route behaves as before, and marking as read or unread sends none. The reader keeps its own check.

**Bug Fix Context:**
Only the web reader guarded against a page number from a replaced file: a direct request with page 4 of an old 6-page file marked its 3-page replacement finished.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 18)

## [2026-12-23 09:32] Commit Summary

**Change Type:** Fix
**Scope:** web errors

**Summary:**
A full database is answered 507 with code `disk_full` on every route, as the image routes already did, and the schema says so. The reader adds the reason to its note that a place couldn't be saved.

**Rationale:**
One handler in the outermost layer covers routes and the guard alike, with the words the image routes use. Signing in and starting a scan already showed them.

**Bug Fix Context:**
Nothing handled `DatabaseFull` outside the image routes, so saving progress, signing in and starting a scan answered 500 "Something went wrong".

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 18)

## [2026-12-25 00:13] Commit Summary

**Change Type:** Docs
**Scope:** README

**Summary:**
The README names the temporary file that tests write access, and says how to give back single files copied into config.

**Rationale:**
The probe is the one write to a library folder, on a writable mount. Single wrongly owned files among the covers and cached pages are not looked for at start.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-23 08:49] Commit Summary

**Change Type:** Fix
**Scope:** repository

**Summary:**
Git now ignores what following the README makes inside a clone: `compose.yml`, the `comics` and `manga` folders, the backup and the `config` folders set aside by restoring or going back.

**Rationale:**
The repository is public. A `compose.yml` holds paths from the owner's machine, and a backup holds their library's titles.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 18)

## [2026-12-23 08:49] Commit Summary

**Change Type:** Docs
**Scope:** project documents

**Summary:**
The README is now an install guide for someone with a home server. New: `CONTRIBUTING.md`, `ARCHITECTURE.md`, and ADRs 0002 (Python web app) and 0003 (SQLite job queue). `TODO.md` and `CLAUDE.md` say what is built. Two screenshots that nothing used, showing a line the app no longer has, are deleted.

**Rationale:**
The documents say what this version can't do and what has not been tried: a Linux host, a real manga collection, a reverse proxy in front. The install, proxy setting, password reset, backup and restore commands were run against a container built from a copy of this branch, as were restarting and going back to an earlier version. ADR 0002 lists the alternatives the design spec weighed.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 18)

## [2026-12-25 00:56] Commit Summary

**Change Type:** Fix
**Scope:** browser tests

**Summary:**
A browser test wheels over an open dialog and its backdrop and expects the page not to move.

**Rationale:**
jsdom has no layout, so only a browser shows it. It passes with the style rule added for the dialogs.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-23 08:49] Commit Summary

**Change Type:** Feature
**Scope:** CI

**Summary:**
The amd64 leg of the container job now runs the browser tests against the image it has just built, with the 20,000-comic timings in a step of their own after the others, and keeps their screenshots and traces for a week when one fails.

**Rationale:**
The timings print what they measured, and apart from the rest a slow runner is easy to tell from a fault. They still block. Steps in that job reuse the image without passing it between jobs. One processor type is enough for what a browser sees. The traces hold only generated comics and the test server's own generated password.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 18)

## [2026-12-23 08:49] Commit Summary

**Change Type:** Feature
**Scope:** end-to-end tests

**Summary:**
Five Playwright tests against the real container (`pnpm --dir web e2e`), in Chromium, Firefox and WebKit. Four run in all three: first run to the last page, manga read right to left and resumed, a file moved on disk, and axe on the setup, libraries, library, comic and reader pages. The fifth, the timings with 20,000 comics, runs in Chromium only. `@playwright/test` 1.66.0 and `@axe-core/playwright` 4.14.1 are new development dependencies (Apache-2.0 and MPL-2.0).

**Rationale:**
Each test starts a container of its own, run as the compose example runs it, on a free port of 127.0.0.1, and removes it afterwards, so no test depends on another. Nothing is retried, and every wait is for something the page shows or a request it makes. The 20,000 comics are real one-page files that the scanner finds: making them takes about half a minute, and so does scanning them, so no shortcut through the database is needed. The reader's comic among them has pages the size of scanned ones. Each test was seen to fail on an image broken on purpose: among other faults, a turn that fetches its page again, two manga pages in the wrong order, and a server that stores no progress. So the timing test also fails if a turn asks for the page it is about to show, and the last check of a first run is made after a reload. A build that fails or is interrupted removes its image, a failed test attaches both outputs of the server, and a copy of the source without its history can run the tests.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 18)

## [2026-12-23 07:04] Commit Summary

**Change Type:** Feature
**Scope:** container

**Summary:**
`compose.example.yml`; a CI job that builds the image on amd64 and arm64 runners and runs the container test; a weekly workflow that builds it without any cache and scans it for fixable vulnerabilities; and the rest of that test: a killed worker, stopping under load, recreating the container, running read-only with four capabilities, a changed PUID, `--user`, folders that can't be used, and the compose file as written.

**Rationale:**
The compose file binds to this computer only, mounts libraries read-only and allows 30 seconds to stop. The scan is not part of the pull request checks: their cached package layer would keep being reported after Debian had fixed it, and block unrelated changes. The weekly run installs the packages afresh. It reports only what has a fix, at high severity and above, and, like any scheduled workflow, runs only once it is on the default branch. Grype's version is pinned as well as the action. Nothing is pushed to a registry.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 17)

## [2026-12-25 00:13] Commit Summary

**Change Type:** Docs
**Scope:** container

**Summary:**
The entrypoint says why single files with another owner are not looked for.

**Rationale:**
Leaving it out is a choice, to keep starting quick on slow disks.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-25 00:13] Commit Summary

**Change Type:** Fix
**Scope:** reset-password

**Summary:**
The command it says to run is printed whole, with the database's group as well as its owner, and the container test runs it.

**Rationale:**
Both numbers come from the database, or from its folder where the database cannot be looked at.

**Bug Fix Context (if applicable):**
docker exec gives a user number it knows nothing of the root group, so SQLite's files could be made for that group.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-25 09:00] Commit Summary

**Change Type:** Fix
**Scope:** images

**Summary:**
A cover or cached page that may not be read is made again, and no cover job is queued where it could not be saved.

**Rationale:**
A file copied into Tankobox's folders by another user can be replaced, as the folder is ours.

**Bug Fix Context (if applicable):**
Such a file was answered with an error for good, or taken to be a cover that was there.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-23 07:04] Commit Summary

**Change Type:** Feature
**Scope:** container

**Summary:**
A Docker image for amd64 and arm64 that runs `tankobox serve` as `PUID:PGID`, with a health check, and `tests/e2e/test_container.sh`, which builds it and checks what is in the build context and the image, that comics of every kind are scanned and served, that nothing runs as root or keeps a group or capability of root's, and that no file or folder in a library changes.

**Rationale:**
The entrypoint runs as root only to fix the ownership of `/config`, then drops to the user before starting `tini`: a root `tini` would need the capability to signal a process of another user. Only what has the wrong owner is changed, and the cover and page folders are gone through only when the folder, or one that files are made in, has the wrong owner, contents first so that an interrupted change is finished later. `.dockerignore` excludes everything and names what is needed. Publishing an image is left for later.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 17)

## [2026-12-23 07:01] Commit Summary

**Change Type:** Feature
**Scope:** cli

**Summary:**
`reset-password` run as root first becomes the owner of the database, and says how to run it as that user if it may not.

**Rationale:**
`docker exec` runs as root by default, which could leave database files the server can't write. The command looks after it, so that nobody has to know to pass `--user`.

Another user who may not change the database, or may not enter its folder, gets the same message rather than a traceback or being told that setup has not been done.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 17)

## [2026-12-25 00:13] Commit Summary

**Change Type:** Fix
**Scope:** supervisor

**Summary:**
On Linux a process group that may not be signalled is looked at, and counts as there while anything in it runs.

**Rationale:**
macOS refuses a group of ended processes only, so it keeps counting as gone there. Where nothing of the group can be seen, it counts as gone, or the replacement would wait for good.

**Bug Fix Context (if applicable):**
PermissionError was taken as nothing left, so a replacement could start beside a running process.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-23 07:01] Commit Summary

**Change Type:** Fix
**Scope:** container

**Summary:**
The supervisor no longer waits for a process that has ended but that nobody has reaped before it starts a replacement.

**Rationale:**
A process group exists until its last member is reaped, so waiting for the group to empty depended on whatever inherits orphans.

A replacement that has waited 5 seconds for what cannot be killed now says so, once.

**Bug Fix Context (if applicable):**
Run under a parent that never reaps, as `su` is, a killed `unar` stayed a zombie and the replacement never started. It showed as a test run that hung on Linux. On Linux the members' states are now read from `/proc`; macOS refuses to signal a group of ended processes, which is taken as the answer there.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 17)

## [2026-12-23 07:00] Commit Summary

**Change Type:** Feature
**Scope:** container

**Summary:**
`tankobox serve` upgrades the database and then runs the web and worker processes, restarting one that ends. SIGTERM and SIGINT stop both and exit 0; what is still running after 20 seconds is killed. After 5 restarts in 60 seconds the other process is stopped and the command exits with 1. `tankobox web` and `tankobox worker` run one process.

**Rationale:**
The database is upgraded once, before either process starts, as two that create it at once find it locked. Each process leads its own process group, so that the `unar` and `djxl` it leaves behind can be killed, and a replacement starts only when the group is empty. The waits before a restart double, from half a second to 8. Signals are only noted by the handlers and acted on by the loop, so that one arriving during the upgrade or between the two starts leaves nothing behind. A configuration folder that can't be written and library folders that can't be read are said in one line each.

A signal that arrives while Python is still importing the application is collected too: the handlers are installed first, by a module that imports only the standard library.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 17)

## [2026-12-23 06:59] Commit Summary

**Change Type:** Fix
**Scope:** scanner

**Summary:**
A scan that is stopped while it draws covers no longer logs a warning with a traceback for each.

**Rationale:**
The cover is made when it is first asked for, so there is nothing to report. Other failures are still logged.

**Bug Fix Context (if applicable):**
Stopping a decoder raises `AbortedError`, which `_cover` caught with everything else.

**References:**
- TODO.md: Feature, Part B first usable version

## [2026-12-23 05:32] Commit Summary

**Change Type:** Fix
**Scope:** reader

**Summary:**
A closing tab now holds back every place in a file the reader has been told is another one, not only an end.

**Rationale:**
The server moves a page past the end of the new file to its last page, which finishes the comic, and a closing page cannot ask how long the new file is. The place is lost rather than the comic marked read.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 16)

## [2026-12-23 05:25] Commit Summary

**Change Type:** Fix
**Scope:** reader

**Summary:**
Mark as read or unread only holds the waiting place until it has succeeded, and saving goes on if it fails. A tab closed while the comic is still being asked about sends the place anyway. A turn made while the file is being read again is kept rather than dropped, and an end reached then waits a while for the new file. View closes when the window grows past needing it.

**Rationale:**
The server is the judge of a place in a doubtful file, but cannot be until it has read the new one, so only an end waits for that, for at most a minute or so; other pages are harmless in either file. A page that is closing sends no doubtful end, as that could finish a comic nobody has read. The window rule is written in the stylesheet and again in the reader, and a test holds them together.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 16)

## [2026-12-23 04:04] Commit Summary

**Change Type:** Docs
**Scope:** reader

**Summary:**
Screenshots of the reader with invented, drawn pages: one page, two pages, right to left with the controls shown, and a phone. CLAUDE.md now says the browsing and reading screens exist.

**Rationale:**
The comic page is shown with its Read button. The pictures are made in a scratch library, so nothing from anyone's collection is in them.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 16)

## [2026-12-23 03:47] Commit Summary

**Change Type:** Feature
**Scope:** reader

**Summary:**
A page answered with file_changed makes the reader ask for the comic every two seconds until the scan has read the new file, then carry on from the same page. It says so, and says how many pages there are now if that changed.

**Rationale:**
The server usually answers a stale fingerprint with the new file, so the ETag of pictures and of the list of sizes is what tells, ahead pages included. The place is saved in the new file only where it is well short of its end. The server only queues a scan when it notices, so the new fingerprint is not there at once. The turn count starts again, so that a page moved by a shorter file is not saved, or taken for reaching the end.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 16)

## [2026-12-25 01:33] Commit Summary

**Change Type:** Fix
**Scope:** web reader

**Summary:**
Switching Two pages while zoomed finds the page in the middle of the window again, at the same place across it, and keeps it as the current page.

**Rationale:**
A share of the spread's width means another page once the spread changes.

**Bug Fix Context (if applicable):**
Right-to-left readers were sent back to the start, and others to another page.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-25 01:32] Commit Summary

**Change Type:** Fix
**Scope:** web reader

**Summary:**
A change of fit, zoom or window keeps the middle of what was being read in sight, and a side left where such a change clamped it is not taken for where the person moved.

**Rationale:**
The place is kept as shares of what is drawn, so it survives a trip through sizes with no room for it.

**Bug Fix Context (if applicable):**
The scroll position was left alone while the page changed size under it.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-23 03:46] Commit Summary

**Change Type:** Feature
**Scope:** reader

**Summary:**
F and a button fill the screen where the browser can, and Escape leaves full screen before it leaves the reader. A dialog lists the keys. The controls go after three seconds without the mouse or a finger, never while one has the focus, and the middle of the page shows or hides them.

**Rationale:**
A button tapped with a finger stays hovered, so only a mouse keeps the controls up by being over them; they also stay while View is open. The list of keys starts at its title, not scrolled to its button. A click on a control leaves the focus on the page, so that the control can go and the arrows keep turning. The full screen button is left out where the browser has none, as on an iPhone.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 16)

## [2026-12-23 03:44] Commit Summary

**Change Type:** Feature
**Scope:** reader

**Summary:**
Fit page, fit width, fit height and zoom from 50% to 400%, with panning by drag, wheel and arrow keys where the page is larger than the window; Space and Page Down read down a tall page before turning. A sharper picture is asked for on zooming in and replaces the old one once decoded. Mode, fit and zoom are remembered per library type, a switched direction per comic.

**Rationale:**
While a page is wider than the window the left and right arrows and a finger only pan, so that neither ever turns by accident; Page keys, buttons and clicks still turn. A direction is switched because one comic's details are wrong or missing, so it is kept for that comic alone.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 16)

## [2026-12-25 01:36] Commit Summary

**Change Type:** Fix
**Scope:** reading progress

**Summary:**
A save says how old its place is and which answer it had seen; the server leaves a record stored since then by anyone else, and dates what it stores by when the place was reached. The browser no longer judges this by comparing page numbers.

**Rationale:**
Only the server sees every writer. A browser's clock is trusted for at most 30 days.

**Bug Fix Context (if applicable):**
A retry could undo a newer reading made elsewhere, or be dropped though it was the newest.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-23 04:50] Commit Summary

**Change Type:** Feature
**Scope:** reader

**Summary:**
Reading progress is saved half a second after a turn, and at once when the reader is closed or the page hidden, always with keepalive. A save that fails is tried again, after longer and longer waits and after the reader is closed, and the comic page says so meanwhile. The last page is saved once it is on screen. The comic page has a button that reads Read, Continue on page N or Read again. A reload stays on the page it was on unless something newer has been saved.

**Rationale:**
One saver per comic keeps only the newest place, with a name and a rising count, which a mark as read or unread takes over so that the server ignores a save still on its way. A retry asks first whether the comic has been read elsewhere or its file replaced. A place is saved only once its pictures have come from the file they were asked of. A finished comic read again part way offers Continue. Opening a comic saves nothing; signing out drops what is waiting.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 16)

## [2026-12-23 04:37] Commit Summary

**Change Type:** Feature
**Scope:** reader

**Summary:**
Arrows, Space, Page Up and Down, Home, End and Escape; a click or tap on either side; and a finger swiped across. After a pinch a tap goes by the side of the part on screen.

**Rationale:**
Keys held with Ctrl, Cmd or Alt, and keys in a field or dialog, are left to the browser, and so are a pinch, a drag and a finger it has taken to scroll with.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 16)

## [2026-12-25 01:30] Commit Summary

**Change Type:** Fix
**Scope:** web reader

**Summary:**
The bottom bar's height stops at the measured height of the top bar.

**Rationale:**
A fixed 4rem was too little at large text sizes and with a notch.

**Bug Fix Context (if applicable):**
The bottom bar could lie over Close.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-25 01:29] Commit Summary

**Change Type:** Fix
**Scope:** web reader

**Summary:**
When the page sizes don't load, Two pages is unavailable, and someone who asks for two is told why, with a button to try again.

**Rationale:**
Read one at a time, nothing is missing without the sizes, so nothing is laid over the page.

**Bug Fix Context (if applicable):**
The failed request was ignored.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-23 03:39] Commit Summary

**Change Type:** Feature
**Scope:** reader

**Summary:**
A reader at /comics/{id}/read, a page of its own without the app's header: single or two pages, either direction, turned by buttons, with the next two spreads fetched ahead and the one before kept. The picture on screen stays until the next is decoded. Page changes are announced. On a small window one row holds the place, Previous and Next, the other controls are behind a View button, and the bottom bar never reaches the top one.

**Rationale:**
The page is kept as the anchor, not the spread, so that changing single or double keeps it. Before the sizes of the pages are known the current one is shown alone, not held back. The pictures on screen are the very elements decoded ahead, so that nothing flashes between them. Two rows of controls covered a third of a phone, and at 400% zoom the bars covered each other and Close.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 16)

## [2026-12-23 03:36] Commit Summary

**Change Type:** Feature
**Scope:** reader

**Summary:**
A loader that fetches page pictures, decodes them before they are shown, has at most six on the way, cancels and frees what is no longer wanted, and says why one failed. api() is split so that a picture goes the same way as other requests. The allowed page widths are generated from the API as a list. A page whose ETag names another file than the one asked for, or that the comic no longer has, fails as file_changed, so pages of two files are never shown together.

**Rationale:**
Fetching with fetch rather than by <img> lets a preload be cancelled and an error be read. Generating the widths (openapi-typescript --enum-values) means no second copy of the list to fall behind.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 16)

## [2026-12-23 03:35] Commit Summary

**Change Type:** Feature
**Scope:** reader

**Summary:**
Spreads for single and double mode in both directions, with the cover and wide pages alone and unmeasured pages taken as tall, and the drawn size of a spread for fit width, fit height and zoom.

**Rationale:**
Plain functions, so that random page lists can be checked without a browser. Zoom is a share of the size that shows the whole spread, as a page's own pixels are not known to the app.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 16)

## [2026-12-23 03:35] Commit Summary

**Change Type:** Fix
**Scope:** web

**Summary:**
Two faults found in review of the browsing screens. While the bar saying part of a list did not load is up, the keys leave room for it. A missing comic that comes back has its cover asked for again. A test of stored places is renamed.

**Rationale:**
Each fault has a test that failed before the change.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 16)

## [2026-12-25 00:17] Commit Summary

**Change Type:** Fix
**Scope:** library page

**Summary:**
A series with no comics says so, or that there are none without a series, in the covers and the list.

**Rationale:**
The series is not treated as a filter, so clearing a search stays within it.

**Bug Fix Context (if applicable):**
Any empty answer with no search or status filter said the library had no comics.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-23 03:19] Commit Summary

**Change Type:** Docs
**Scope:** web, project

**Summary:**
Screenshots of the browsing screens and the comic page, and CLAUDE.md brought up to date with them.

**Rationale:**
All titles and covers in the screenshots are invented and drawn by a script; nothing comes from a real library.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 15)

## [2026-12-23 03:12] Commit Summary

**Change Type:** Feature
**Scope:** web

**Summary:**
A list view and a series view for a library. The list has a comic a line, two on a narrow screen. The series view has a cell for each series with its cover, count and unread count, comics with none grouped, and choosing one shows its comics with a way back. Both can try a failed page again.

**Rationale:**
Both use the same virtual grid, so keyboard use, restoring the place and focus work alike. The series list has no order or status filter on the server, so those controls are hidden there.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 15)

## [2026-12-23 03:12] Commit Summary

**Change Type:** Feature
**Scope:** web

**Summary:**
A scan of the library that is open refreshes what is on screen, at most about once in 2 seconds, without moving the scroll position or the focus.

**Rationale:**
Only the pages in view are being watched by TanStack Query, so a refresh never fetches thousands of comics. It waits while a request is on its way, whose answer may be from before the news. The scans and libraries the app already keeps current drive it, so it works when polling too.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 15)

## [2026-12-25 00:20] Commit Summary

**Change Type:** Docs
**Scope:** comic page

**Summary:**
The comment on leaving a removed comic now says what Forward does, and a test shows it.

**Rationale:**
Replacing the entry instead would leave the library twice in the history and lose the grid's place.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-23 03:11] Commit Summary

**Change Type:** Feature
**Scope:** web

**Summary:**
A library's page at /libraries/<id>: covers with search, sort, order, a filter by status and the total, all in the address. Going back or reloading returns to the same place. A page that could not be fetched can be tried again from wherever the list is scrolled to. Each library with comics links to it; a comic links back, and removing one goes back to the list as it was, leaving no step that leads to the removed comic.

**Rationale:**
Filters replace the history entry, so Back leaves the library. The router's scroll restoration is on for other pages and off for this one, where only the grid knows how tall the page is. The list carries no reason for an unreadable comic, so a cell says what the state means and the comic page gives the server's reason.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 15)

## [2026-12-25 00:14] Commit Summary

**Change Type:** Fix
**Scope:** remembered places

**Summary:**
A stored place needs whole, nonnegative indexes and a finite distance, under a text key. A bad record is dropped alone.

**Rationale:**
Checked where storage is read, the one way in.

**Bug Fix Context (if applicable):**
Anything in a list was taken as a place, so a bad one put NaN into the grid's rows.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-25 00:14] Commit Summary

**Change Type:** Fix
**Scope:** search box

**Summary:**
The search input has name=q, the query parameter it fills.

**Rationale:**
Every form control has a name.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-23 03:10] Commit Summary

**Change Type:** Feature
**Scope:** web

**Summary:**
What a library's page is built from: a list fetched 200 at a time as it comes into view, which says which pages failed and tries them again, and fetches again the pages that hold the same comic; a search box that waits 250 ms after typing pauses, and until Japanese has been composed; and a 'Try again' bar that stays in view.

**Rationale:**
Pages are by offset, so a list can move between two answers: the newest gives the total, and a doubled comic is asked about once, never in a loop. Composition events mark when the box holds what the person has not finished writing.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 15)

## [2026-12-23 03:09] Commit Summary

**Change Type:** Feature
**Scope:** web

**Summary:**
Where each list was left is kept in the tab's session storage, under its history entry, so reloading the list, or a comic opened from it, returns to the same place. The latest 50 are kept, and a browser that refuses storage still remembers while the page is open.

**Rationale:**
Session storage lasts as long as the history it is keyed by. The router's own scroll restoration is off for a library's page, as only the grid knows how tall that page will be.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 15)

## [2026-12-25 00:19] Commit Summary

**Change Type:** Fix
**Scope:** comic page

**Summary:**
The button is marked aria-disabled and ignores a second press.

**Rationale:**
As the other buttons that wait.

**Bug Fix Context (if applicable):**
A disabled button loses the focus in a browser.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-25 00:19] Commit Summary

**Change Type:** Fix
**Scope:** comic page

**Summary:**
The button takes the focus whenever the libraries' error is shown.

**Rationale:**
As the folder picker does.

**Bug Fix Context (if applicable):**
Trying again replaced the button, so a second failure left focus on the page.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-25 00:18] Commit Summary

**Change Type:** Fix
**Scope:** comic page

**Summary:**
If the libraries can't be read, the comic page says so and offers to try again.

**Rationale:**
Guessing comics names a manga chapter an issue.

**Bug Fix Context (if applicable):**
Only the comic's own error was shown.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-25 00:17] Commit Summary

**Change Type:** Fix
**Scope:** comic page

**Summary:**
A stored mark changes only the progress of the cached comic, and the comic is read again.

**Rationale:**
Reading again cancels a read that was begun before the mark, which would otherwise put the old progress back.

**Bug Fix Context (if applicable):**
The whole cached comic was replaced with the copy the page had drawn.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-23 03:09] Commit Summary

**Change Type:** Feature
**Scope:** web

**Summary:**
A page for one comic at /comics/$comicId: cover, title, the stored details under plain names, the file, progress, mark as read or unread, and removing a missing comic after a confirmation that says no file is deleted. Its links, the header's name, the way out of a page that is not there and the folder picker's rows are at least 44 px high.

**Rationale:**
Both mark buttons stay and are only marked as unavailable, so the focus is never lost to a button that goes away. Field names the server gives are translated in strings.ts, and one not listed is shown as it is. A missing comic with no stored cover will never get one, so it is asked for once.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 15)

## [2026-12-25 00:13] Commit Summary

**Change Type:** Fix
**Scope:** virtual grid

**Summary:**
An arrow key at the edge of a grid is no longer swallowed, so the page scrolls. Home, End and the page keys still are.

**Rationale:**
Natively those would take the page far from the item with the focus.

**Bug Fix Context (if applicable):**
The default was prevented before it was known whether the focus would move.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-23 03:08] Commit Summary

**Change Type:** Feature
**Scope:** web

**Summary:**
A grid of covers that draws only the rows near the view, with one tab stop moved by the arrow keys, keeping the first comic on screen through a change of width and returning to it on going back. A problem with a file has two lines, and a cell that could not be fetched says so.

**Rationale:**
The ARIA layout grid: one tab stop over a set of links, with row and column positions told while only some are drawn. TanStack Virtual's window virtualiser scrolls the page itself, which suits a phone.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 15)

## [2026-12-25 00:12] Commit Summary

**Change Type:** Fix
**Scope:** cover loading

**Summary:**
A cell far from view no longer settles, so its cover waits the dwell once it comes into view.

**Rationale:**
The timer runs only for a near cell; one already settled is unchanged.

**Bug Fix Context (if applicable):**
A far cell settled after 600 ms, so its cover was asked for the moment it was scrolled to.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-23 03:07] Commit Summary

**Change Type:** Feature
**Scope:** web

**Summary:**
A cover that loads only once its cell stays in view (120 ms), with rows just out of view waiting until scrolling stops (600 ms), four at a time with those on screen first, retried with growing waits while the server draws it, and never a broken image. Where no picture can come, it is asked for once.

**Rationale:**
The browser allows six connections over plain HTTP and asking for a cover queues a job, so cells scrolled past must ask for nothing. A real browser showed that a single dwell was not enough: overscan cells stay drawn much longer than they are seen, and a flick asked for about 1,040 covers.

**References:**
- TODO.md: Feature, Part B first usable version (plan Task 15)

## [2026-12-25 00:13] Commit Summary

**Change Type:** Docs
**Scope:** application ports

**Summary:**
The errors rule in the plan and the decision record says that a full database is answered with 507 disk_full.

**Rationale:**
They said every failure but a busy database is a 500, which no longer holds.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-25 09:00] Commit Summary

**Change Type:** Test
**Scope:** scan tests

**Summary:**
Covers a single file that disappears while it is read.

**Rationale:**
It is the check that scan_reading shares with the reader and the cover job.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-23 02:25] Commit Summary

**Change Type:** Refactor
**Scope:** web, scanning, ports, docs

**Summary:**
`web/app.py` answers 503 for `DatabaseBusy` only; the branch for SQLAlchemy's own error is gone. The scanner uses `check_still_there` from `comic_files` instead of its own copy. The spec, `CLAUDE.md`, ADR 0001 and the port docstrings are brought up to date: what a storage without local paths can't give, the other use of `local_path`, and `ToolError` from the readers.

**Rationale:**
Every database access of the web process goes through the unit of work, which already turns a locked database into `DatabaseBusy`, including session opening, commit and rollback; the health route catches everything itself. So nothing could reach the removed branch.

**References:**
- TODO.md: Refactor, application ports, phase 7

## [2026-12-23 02:05] Commit Summary

**Change Type:** Test
**Scope:** libraries

**Summary:**
A folder replaced by a link out of the libraries folder while a new library is checked is refused.

**Rationale:**
The overlap check now has its own handler for this, which no test reached. The test passes before and after the refactor.

**References:**
- TODO.md: Refactor, application ports, phase 7

## [2026-12-23 01:57] Commit Summary

**Change Type:** Docs
**Scope:** docs

**Summary:**
CLAUDE.md, ADR 0001, the plan and `TODO.md` describe the finished shape: no list of exceptions, and where each interface is and what implements it. `CoverStore` says why the notes of failed covers are not behind it.

**Rationale:**
Phase 7 is the last. Moving the notes would have added two methods without making the cover job simpler.

**References:**
- TODO.md: Refactor, application ports, phase 7

## [2026-12-23 01:57] Commit Summary

**Change Type:** Fix
**Scope:** images

**Summary:**
A page or page-list request that found a changed file on a full disk now answers 507 `disk_full`, as the cover route does, instead of 500.

**Rationale:**
The request records the change by queueing a scan, and `DatabaseFull` from that write went unhandled. It is turned into `DiskFullError` where the write is made. The 500's two log lines, with their tracebacks, go with it.

**References:**
- TODO.md: Refactor, application ports, phase 7

## [2026-12-23 01:56] Commit Summary

**Change Type:** Refactor
**Scope:** libraries

**Summary:**
`LibraryFolders` gains `is_mounted` and `overlapping` and loses `root`; `resolve` answers with the folder's path in the libraries folder. The comparison of folders moves to `infrastructure/library_folders.py`, so `application/libraries.py` no longer uses `pathlib`. One test patches the comparison where it now is.

**Rationale:**
Carried over from phase 3. The same checks run in the same order: the new folder is resolved first, then each library's, stopping at the first overlap, and still outside the write lock where it was before.

**References:**
- TODO.md: Refactor, application ports, phase 7

## [2026-12-23 01:53] Commit Summary

**Change Type:** Refactor
**Scope:** storage, layer check

**Summary:**
Adds `application/ports/storage.py`: `Storage`, its plain types and errors (`StorageStatus`, `StorageUnavailable`, `PathOutsideRoot`, `DiskFile`, `Skipped`) and `Storages`, which gives the storage of a library. `ImageService`, the cover job and the scanner take one where they took the libraries folder; `web` and `worker` pass `storage_for` with the folder bound. `application` now imports nothing from `infrastructure`, so the layer test's list and its tests are gone. The tests change only their imports and setup.

**Rationale:**
The port says nothing of local folders, so cloud storage can implement it. `storage_for` keeps its signature, so its tests are untouched.

**References:**
- TODO.md: Refactor, application ports, phase 7

## [2026-12-23 01:50] Commit Summary

**Change Type:** Refactor
**Scope:** scanning, images, wiring

**Summary:**
`ImageService`, the cover job and the scanner take the opener, and the scanner the `ComicInfo.xml` parser, as arguments; `web` and `worker` pass `open_comic` and `parse_comicinfo`. `application` no longer imports either, and the layer test's list shrinks. The tests change only how they build these and where they patch the opener.

**Rationale:**
They are passed in as the unit of work and drawing already are. Two plain callables are enough, so no object was made to hold them.

**References:**
- TODO.md: Refactor, application ports, phase 7

## [2026-12-23 01:48] Commit Summary

**Change Type:** Refactor
**Scope:** comics

**Summary:**
Adds `application/ports/comics.py` with the errors reading a comic raises, `Limits`, `ComicSource`, and the `ComicReader`, `OpenComic` and `ParseComicInfo` protocols. The readers' base class in `infrastructure/archives` is now `ArchiveReader`, and the archive package exports only `open_comic`. Every importer changed, with no re-export left. No definition changed.

**Rationale:**
What callers handle belongs to the application, so that it can be written without the archive libraries. The base class stays with the readers, as it reads and translates errors. Nothing is wired differently yet.

**References:**
- TODO.md: Refactor, application ports, phase 7

## [2026-12-23 01:10] Commit Summary

**Change Type:** Docs
**Scope:** TODO

**Summary:**
`TODO.md` marks phase 6 of the ports refactor, the scanner, as done.

**Rationale:**
Only phase 7, which moves the storage and comic-reading interfaces into the ports, is left.

**References:**
- TODO.md: Refactor, application ports, phase 6

## [2026-12-23 01:09] Commit Summary

**Change Type:** Refactor
**Scope:** scanning

**Summary:**
The functions that read comics off the job handler's thread move to `application/scan_reading.py`. Their bodies are unchanged; `Read`, `Failed`, `read_all` and `system_words` lose their leading underscore, as the scanner now imports them. Their log lines still go under the scanner's name, and the scanner's own unused logger is removed.

**Rationale:**
`scanning.py` had grown long, and reading, which never touches the database, is a clear seam. The scanner now imports only `storage` from `infrastructure`.

**References:**
- TODO.md: Refactor, application ports, phase 6

## [2026-12-23 01:06] Commit Summary

**Change Type:** Refactor
**Scope:** scanning

**Summary:**
The scanner reads and writes through `ScanRepositories` and draws covers through `CoverStore` and `Drawing`, so it no longer imports SQLAlchemy, the tables or `infrastructure.db`. `scan_library` and `queue_all_scans` take a `UnitOfWork`, and the worker passes it. `listing` and `scanning` leave `NOT_CONVERTED`, which is now empty and removed with its tests. The tests only change how they build and patch the scanner. A database failure in a scan is now `DatabaseBusy`, `DatabaseFull` or `DatabaseUnavailable`; the job fails as before.

**Rationale:**
Each transaction keeps what it read and wrote, in the same order. Old and new scanners gave the same tables, job results and log lines on random histories of file changes, and lock time and statement totals match on 20,000 comics. Each comic is taken out of the maps once it is written, or memory grows when everything has moved.

**References:**
- TODO.md: Refactor, application ports, phase 6

## [2026-12-23 00:38] Commit Summary

**Change Type:** Refactor
**Scope:** scanning

**Summary:**
Adds `application/ports/scanning.py`, `SqliteScans` and its tests. `Drawing.make_cover` takes the way to stop waiting for a decoder, which the scanner needs. Nothing uses the repository yet.

**Rationale:**
The port says what the scanner wants, in frozen records; the repository keeps ORM rows inside, so that the statements and their order stay as they are. Kept apart from the conversion so each can be reviewed.

**References:**
- TODO.md: Refactor, application ports, phase 6

## [2026-12-23 00:37] Commit Summary

**Change Type:** Refactor
**Scope:** images, tests

**Summary:**
The drawing module now logs as `tankobox.infrastructure.image_drawing`: **the logger name in its log lines changes** from `tankobox.application.image_drawing`, a module that no longer exists. The layer test excuses only the packages it names, not the modules below them. A test docstring is corrected.

**Rationale:**
Carried over from the phase 5 review.

**References:**
- TODO.md: Refactor, application ports, phase 6

## [2026-12-22 23:51] Commit Summary

**Change Type:** Docs
**Scope:** docs

**Summary:**
CLAUDE.md says where drawing and its limits are now and which imports wait for phase 7, and TODO.md marks phase 5 done.

**Rationale:**
Keeps the status true for the next phase.

**References:**
- TODO.md: Refactor, application ports, phase 5

## [2026-12-22 23:51] Commit Summary

**Change Type:** Refactor
**Scope:** images

**Summary:**
`ImageService`, the cover job and `find_comic` take a unit of work and the image ports; `web` and `worker` build the real ones. None imports a database library, Pillow or `tankobox.config`, and they leave `NOT_CONVERTED`. A locked or failing database now reaches their callers as the application's own error.

**Rationale:**
Each write keeps its one transaction. `open_comic`, `storage_for` and their errors stay direct imports until phase 7, listed one by one in the layer test so that everything else is checked: a port for them now would be replaced then. Existing tests change only in how they build and patch.

**References:**
- TODO.md: Refactor, application ports, phase 5

## [2026-12-22 23:44] Commit Summary

**Change Type:** Refactor
**Scope:** images

**Summary:**
Adds `PageCache`, `CoverStore`, `Drawing` and `JxlDecoder` to `application/ports/images.py`, with `Put` moved there from the page cache, and the `CoverFiles` and `PillowDrawing` adapters.

**Rationale:**
Each has only what serving images and making covers call. The adapters call the existing functions, and the cache and the JPEG XL tool already match their ports.

**References:**
- TODO.md: Refactor, application ports, phase 5

## [2026-12-22 23:43] Commit Summary

**Change Type:** Refactor
**Scope:** images

**Summary:**
Adds `ComicFileRepository` and its SQLite implementation: a comic's file and library as a plain record. Nothing uses it yet.

**Rationale:**
It runs the same two statements as the current lookup. Scans queued for a changed file use the job repositories of the same transaction, so no other write is needed.

**References:**
- TODO.md: Refactor, application ports, phase 5

## [2026-12-22 23:42] Commit Summary

**Change Type:** Refactor
**Scope:** images

**Summary:**
`image_drawing` moves to `infrastructure`, where Pillow is allowed, and leaves `NOT_CONVERTED`. The placeholder image is read by `images`, and `PageChangedError` sits with the other errors of reading a comic.

**Rationale:**
The whole module moves, so no function is split. Its logger keeps its old name, so log lines read as they did. The application still calls it directly until the ports are added.

**References:**
- TODO.md: Refactor, application ports, phase 5

## [2026-12-22 23:40] Commit Summary

**Change Type:** Refactor
**Scope:** images

**Summary:**
The size limits, the formats that are converted or sent as they are, `PageImage`, `Served` and `showable` move from the drawing module to `domain/image_rules.py`, with unit tests.

**Rationale:**
None of them needs Pillow, and the application keeps to them once drawing is in `infrastructure`. Existing tests change only in which module names a limit.

**References:**
- TODO.md: Refactor, application ports, phase 5

## [2026-12-22 23:37] Commit Summary

**Change Type:** Docs
**Scope:** catalog

**Summary:**
The catalogue's docstring names both writers of search rows, and `change_progress` says its rule must only compute and that nothing is stored if it raises, with a test for the second.

**Rationale:**
Carried over from the review of phase 4. The rule runs under the write lock.

**References:**
- TODO.md: Refactor, application ports, phase 5

## [2026-12-22 23:22] Commit Summary

**Change Type:** Docs
**Scope:** docs

**Summary:**
CLAUDE.md lists the catalogue as converted and says how search rows are written, and TODO.md marks phase 4 done.

**Rationale:**
Keeps the status true for the next phase.

**References:**
- TODO.md: Refactor, application ports, phase 4

## [2026-12-22 23:20] Commit Summary

**Change Type:** Refactor
**Scope:** catalog

**Summary:**
The catalogue takes a unit of work and imports no database library or infrastructure. It turns the port's records into what the API shows, and leaves `NOT_CONVERTED`. A locked database now reaches the web layer as `DatabaseBusy`, which gives the same 503.

**Rationale:**
Each use case keeps the one transaction it had. Existing tests change only in how they build the service, and the layer test uses `listing` as its example of an unconverted module.

**References:**
- TODO.md: Refactor, application ports, phase 4

## [2026-12-22 23:17] Commit Summary

**Change Type:** Refactor
**Scope:** catalog

**Summary:**
Adds the catalogue port, with plain records and one method for each thing browsing and reading need, and its SQLite implementation. The application doesn't use it yet.

**Rationale:**
A progress report is judged by a rule the application hands in, so the read, the decision and the write stay one repository method under the write lock. Removing a comic is one method too, and says which of the three things happened without a further query.

**References:**
- TODO.md: Refactor, application ports, phase 4

## [2026-12-22 23:16] Commit Summary

**Change Type:** Refactor
**Scope:** search

**Summary:**
The search tables are written through a `SearchIndex` port, implemented in `infrastructure/search_index.py` with the FTS5 statements and the search conditions. `reindex` takes the repositories of the transaction that changes the comic, and the scanner writes its batches through the same repository. `Document` moves to `domain/search.py`.

**Rationale:**
The statements move as they were. Folding stays outside the repository, so the scanner can still do it before it takes the write lock.

**References:**
- TODO.md: Refactor, application ports, phase 4

## [2026-12-22 23:12] Commit Summary

**Change Type:** Refactor
**Scope:** domain, catalog

**Summary:**
Status, sort and order names, the filter type and the reading progress rules move to `domain/browsing.py`. The catalogue calls them, and they have unit tests.

**Rationale:**
The catalogue port has to name these types, and a port may import only `domain`. The progress rules need no database, so they can be tested without one.

**References:**
- TODO.md: Refactor, application ports, phase 4

## [2026-12-22 23:12] Commit Summary

**Change Type:** Refactor
**Scope:** tests/libraries

**Summary:**
The fake folders in the library rule tests now refuse `recheck_write` while a transaction is open. New tests: asking for a scan tests writing again, and a folder that is away keeps its last known access.

**Rationale:**
Found in the phase 3 review: nothing would have failed if the write test had moved under the lock. Both tests fail when it is moved there.

**References:**
- TODO.md: Refactor, application ports, phase 4

## [2026-12-22 23:02] Commit Summary

**Change Type:** Docs
**Scope:** docs

**Summary:**
CLAUDE.md lists libraries as converted and names the folders port, and TODO.md marks phase 3 done.

**Rationale:**
Keeps the status true for the next phase.

**References:**
- TODO.md: Refactor, application ports, phase 3

## [2026-12-22 23:02] Commit Summary

**Change Type:** Refactor
**Scope:** libraries

**Summary:**
The libraries use case reaches the database only through the ports and the folders only through `LibraryFolders` (`infrastructure/library_folders.py`), and is off the layer test's list. `queue_scan` takes the caller's repositories; the scanner, the cover job and the image service pass those of their own session. Fast unit tests cover the overlap, naming and approval rules.

**Rationale:**
Each old transaction is one `read()` or `write()` block, or stays the caller's, and disk access stays outside them as before. Removing deletes the record before cancelling its jobs, so that the unknown library is told apart by the removal itself; both are still one transaction. A failing database now raises `DatabaseUnavailable` rather than SQLAlchemy's error, which the web layer answers as before.

**References:**
- TODO.md: Refactor, application ports, phase 3

## [2026-12-25 00:13] Commit Summary

**Change Type:** Fix
**Scope:** in-memory unit of work

**Summary:**
An in-memory library keeps its status, and a shared contract case lists an offline one.

**Rationale:**
The two versions must answer alike for the same state.

**Bug Fix Context (if applicable):**
The in-memory version always said online.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-22 22:59] Commit Summary

**Change Type:** Refactor
**Scope:** application ports, infrastructure

**Summary:**
The library ports (`application/ports/libraries.py` and `folders.py`) with the SQLite repository, an in-memory one and contract tests run against both. The rules for hidden and unstorable names move to `domain/names.py`, and `WriteAccess` to the ports. `storage_for` asks only for a record's location and root path. The libraries use case does not use the ports yet.

**Rationale:**
The use case can't build a storage itself, so it needs a small port for folders that stays after the last phase. Moving the `Storage` protocol now would have brought `ComicSource` with it. Conditional writes (approving, removing) are one repository method each.

**References:**
- TODO.md: Refactor, application ports, phase 3

## [2026-12-22 22:55] Commit Summary

**Change Type:** Fix
**Scope:** tests, docs

**Summary:**
The in-memory `record` refuses an unknown job, and `requeue_stale` and `give_up_stale` ignore one, as SQLite does; a contract test pins both. The test of a reader that stops reading waits for its place to be given up instead of expecting it at once. The plan says in-memory versions can't show waiting or races, as the ADR does.

**Rationale:**
Left over from the review of phase 2.

**References:**
- TODO.md: Refactor, application ports, phase 3

## [2026-12-25 00:13] Commit Summary

**Change Type:** Docs
**Scope:** plan, job queue

**Summary:**
The plan shows worker_is_alive as a method of JobQueue.

**Rationale:**
It moved there with the job ports.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-25 00:13] Commit Summary

**Change Type:** Refactor
**Scope:** job queue

**Summary:**
The service records a failed item with one call, and holds_claim is gone.

**Rationale:**
record() checks the claim itself.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-22 22:41] Commit Summary

**Change Type:** Docs
**Scope:** docs

**Summary:**
CLAUDE.md lists jobs as converted, TODO.md marks phase 2 done, and ADR 0001 says what the in-memory versions cannot show: waiting and races.

**Rationale:**
The in-memory version does refuse a second writer, so "locking" was not accurate.

**References:**
- TODO.md: Refactor, application ports, phase 2

## [2026-12-22 22:41] Commit Summary

**Change Type:** Refactor
**Scope:** jobs

**Summary:**
The job queue reaches the database only through the ports, and `application.jobs` is off the layer test's list. Queueing, the cancelled check and the library removal that cancels jobs take the caller's repositories as a required argument; unconverted callers pass those of their own session. Reading jobs and the worker's heartbeat are methods of `JobQueue`. A busy database is `DatabaseBusy` and a full one `DatabaseFull`. Fast unit tests cover the queue's rules.

**Rationale:**
Each old transaction is one `read()` or `write()` block, or stays the caller's. The worker needs no translation of SQLAlchemy's lock error: what it retries only ever calls the queue, which raises `DatabaseBusy`. Unconverted handlers' own errors fail the job as before.

**References:**
- TODO.md: Refactor, application ports, phase 2

## [2026-12-25 00:13] Commit Summary

**Change Type:** Refactor
**Scope:** job queue ports

**Summary:**
Recording a failed item takes the claim, and the repository records only while it is current.

**Rationale:**
The decision record keeps a conditional write inside one method, so no caller can read and then write.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-22 22:30] Commit Summary

**Change Type:** Refactor
**Scope:** application ports, infrastructure

**Summary:**
The job ports (`application/ports/jobs.py`) with their SQLite implementation, an in-memory one and contract tests run against both. `Job`, `JobSummary`, `JobState` and `Lane` are defined with the ports and still exported by `application.jobs`. The job queue does not use the repositories yet.

**Rationale:**
Conditional writes are one repository method each, so the database still decides them. Taking back stale jobs is one update that disowns them, then one per job in the same write, which leaves the retry limit and its message in the application.

**References:**
- TODO.md: Refactor, application ports, phase 2

## [2026-12-22 22:30] Commit Summary

**Change Type:** Refactor
**Scope:** application ports, infrastructure

**Summary:**
`DatabaseFull`, a `DatabaseUnavailable`, is what the unit of work raises when the database cannot grow. Nothing catches it yet.

**Rationale:**
Cover requests answer a full disk with its own error. Once they queue through the ports they need a type for it, not the error's text.

**References:**
- TODO.md: Refactor, application ports, phase 2

## [2026-12-22 21:58] Commit Summary

**Change Type:** Refactor
**Scope:** tests, architecture

**Summary:**
The layer test covers `application`: only `domain`, itself, the standard library without its database modules, and `argon2`. Modules not converted yet are listed, a listed module that no longer needs to be fails the test, and nothing under `ports/` can be listed.

**Rationale:**
The list makes the remaining work visible and stops a converted module from slipping back.

**References:**
- TODO.md: Refactor, application ports, phase 1

## [2026-12-22 21:58] Commit Summary

**Change Type:** Refactor
**Scope:** login

**Summary:**
The login use cases reach the database only through the ports. `web` and `cli` build the SQLite unit of work, the web layer answers 503 for `DatabaseBusy` as well as SQLAlchemy's lock error, and the login rules have unit tests that need no database.

**Rationale:**
Each old transaction is one `read()` or `write()` block, so what was atomic still is. Session renewal tolerates `DatabaseUnavailable`, so any database that can't write puts it off, as before; only a busy one is answered with 503.

**References:**
- TODO.md: Refactor, application ports, phase 1

## [2026-12-25 00:12] Commit Summary

**Change Type:** Fix
**Scope:** in-memory unit of work

**Summary:**
Renewing a session to a time without a time zone is refused, as SQLite refuses it.

**Rationale:**
Tests without a database must not accept what the real one rejects.

**Bug Fix Context (if applicable):**
Only add() checked the time zone, so renew() stored a naive time.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-22 21:53] Commit Summary

**Change Type:** Refactor
**Scope:** application ports, infrastructure

**Summary:**
The unit of work, `DatabaseUnavailable` with its subclass `DatabaseBusy`, and the login repositories, with their SQLite implementation, an in-memory one for tests and contract tests run against both. Nothing uses them yet.

**Rationale:**
Repositories hang off one transaction, so what must be atomic is one `write()` block. The unit of work is generic, so a service sees only the repositories it names. mypy now checks the in-memory version against the ports too, and it locks and refuses as SQLite does. SQLAlchemy's operational errors are translated in one place, around the whole transaction, so entry and commit are covered.

**References:**
- TODO.md: Refactor, application ports, phase 1

## [2026-12-22 21:52] Commit Summary

**Change Type:** Docs
**Scope:** architecture

**Summary:**
Plan and decision record for putting the application layer behind interfaces it owns. The design spec, CLAUDE.md and TODO.md say so.

**Rationale:**
Rick chose this over keeping SQLAlchemy in the application layer; ADR 0001 weighs both.

**References:**
- TODO.md: Refactor, application ports, phase 1

## [2026-12-22 21:44] Commit Summary

**Change Type:** Docs
**Scope:** spikes

**Summary:**
Findings of the ComicTagger spike: matching, limits, the built-in key and the cost for each comic.

**Rationale:**
They let plan 5 choose between adapting ComicTagger and writing our own client. Only counts and scores are recorded.

**References:**
- TODO.md: Task 2, ComicTagger spike

## [2026-12-25 00:16] Commit Summary

**Change Type:** Fix
**Scope:** library forms and card

**Summary:**
Buttons that wait for an answer are marked aria-disabled and ignore a second press. busy.test.tsx presses each twice.

**Rationale:**
As Scan now already does.

**Bug Fix Context (if applicable):**
A disabled button loses the focus in a browser, and nothing put it back after a failure.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-25 00:15] Commit Summary

**Change Type:** Fix
**Scope:** dialogs

**Summary:**
The page does not scroll while a modal dialog is open.

**Rationale:**
Set on the root: overscroll-behavior on the dialog and backdrop holds the page in Chromium only.

**Bug Fix Context (if applicable):**
Wheeling over a dialog scrolled the page behind it.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-25 00:15] Commit Summary

**Change Type:** Fix
**Scope:** folder picker

**Summary:**
When a folder can't be listed, focus goes to the button that tries again or goes back to the top.

**Rationale:**
The button is what a keyboard user does next; the error is an alert, so it is read out anyway.

**Bug Fix Context (if applicable):**
The list had focus and was replaced, which dropped focus to the page.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-25 00:15] Commit Summary

**Change Type:** Fix
**Scope:** edit library dialog

**Summary:**
Saving a blank name moves focus to the name field, as adding a library does.

**Rationale:**
The same behaviour in both forms.

**Bug Fix Context (if applicable):**
The message appeared and focus stayed on Save.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-25 00:14] Commit Summary

**Change Type:** Fix
**Scope:** add and edit library

**Summary:**
The library name fields are marked required and have a name, and each form says in one sentence that all fields are required.

**Rationale:**
Where all fields are required one sentence is enough.

**Bug Fix Context (if applicable):**
Nothing told a screen reader, or the eye, that the name had to be filled.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-22 21:44] Commit Summary

**Change Type:** Docs
**Scope:** docs

**Summary:**
Screenshots of the setup, sign-in and library screens, made with generated comics. A comment on the library card now says which scan it shows.

**Rationale:**
Pull requests that change screens need screenshots, and the README will use them.

**References:**
- TODO.md: Part B first usable version, plan Task 14

## [2026-12-22 21:37] Commit Summary

**Change Type:** Fix
**Scope:** web

**Summary:**
The focus ring around the compose instructions keeps clear of the text.

**Rationale:**
It touched the words.

**References:**
- TODO.md: Part B first usable version, plan Task 14

## [2026-12-22 21:37] Commit Summary

**Change Type:** Fix
**Scope:** web

**Summary:**
A scan is owed from before a type change is sent, and dropped again only if the server refuses the change.

**Rationale:**
A change can be made and its answer lost, after which saving again sent no scan.

**References:**
- TODO.md: Part B first usable version, plan Task 14

## [2026-12-22 21:37] Commit Summary

**Change Type:** Fix
**Scope:** web

**Summary:**
Live updates keep a library's running scan on its card when a newer one queues or is cancelled behind it, and fetch the next one when it ends.

**Rationale:**
Same rule as the server: a running scan first, otherwise the newest. Cancel scan then acts on the scan that is running.

**References:**
- TODO.md: Part B first usable version, plan Task 14

## [2026-12-22 21:30] Commit Summary

**Change Type:** Fix
**Scope:** web

**Summary:**
A failed Mark as missing shows its error even when the card has no scan yet.

**Rationale:**
The first request that matched the card's scan was taken, even one that had not failed, which hid the error.

**References:**
- TODO.md: Part B first usable version, plan Task 14

## [2026-12-22 21:29] Commit Summary

**Change Type:** Fix
**Scope:** web

**Summary:**
The list of failures is hidden while a library is offline.

**Rationale:**
The card already says it is offline; the list repeated it less clearly.

**References:**
- TODO.md: Part B first usable version, plan Task 14

## [2026-12-22 21:29] Commit Summary

**Change Type:** Fix
**Scope:** web

**Summary:**
Choose another folder returns to the folder that was open.

**Rationale:**
It went back to the top.

**References:**
- TODO.md: Part B first usable version, plan Task 14

## [2026-12-22 21:29] Commit Summary

**Change Type:** Fix
**Scope:** web

**Summary:**
The scan started by Mark as missing is announced even if it is over at once.

**Rationale:**
Only Scan now was remembered as asked for.

**References:**
- TODO.md: Part B first usable version, plan Task 14

## [2026-12-22 21:29] Commit Summary

**Change Type:** Fix
**Scope:** web

**Summary:**
An error from scan now, cancel or mark as missing goes when a newer scan appears.

**Rationale:**
It stayed on the card through later scans.

**References:**
- TODO.md: Part B first usable version, plan Task 14

## [2026-12-22 21:28] Commit Summary

**Change Type:** Fix
**Scope:** web

**Summary:**
Opening a folder with none inside is announced through a status region.

**Rationale:**
The disabled option that says so is not read out by itself.

**References:**
- TODO.md: Part B first usable version, plan Task 14

## [2026-12-22 21:28] Commit Summary

**Change Type:** Fix
**Scope:** web

**Summary:**
The highlighted folder keeps a highlight when the system forces its colours.

**Rationale:**
Backgrounds are replaced there, so it could not be told apart.

**References:**
- TODO.md: Part B first usable version, plan Task 14

## [2026-12-22 21:27] Commit Summary

**Change Type:** Fix
**Scope:** web

**Summary:**
The folder picker focuses the compose instructions when they appear, and the list when it returns.

**Rationale:**
Focus fell to the top of the page and nothing was read out.

**References:**
- TODO.md: Part B first usable version, plan Task 14

## [2026-12-22 21:27] Commit Summary

**Change Type:** Fix
**Scope:** web

**Summary:**
A scan owed after a type change is remembered until one is asked for successfully.

**Rationale:**
Saving again after a failed scan request sent no scan and closed as if it had worked.

**References:**
- TODO.md: Part B first usable version, plan Task 14

## [2026-12-22 21:27] Commit Summary

**Change Type:** Fix
**Scope:** web

**Summary:**
Cards read each library's latest scan from its own route, and live updates ignore other kinds of job.

**Rationale:**
The newest 100 jobs could push a scan off its card, which also re-enabled Scan now while it ran.

**References:**
- TODO.md: Part B first usable version, plan Task 14

## [2026-12-22 21:17] Commit Summary

**Change Type:** Feature
**Scope:** web

**Summary:**
Library screens: add a library with a keyboard folder picker, the list with scan progress and failures, offline, read-only and missing-comic states, edit and remove, and live updates over one shared connection with polling as the fallback.

**Rationale:**
Status is announced by quarters, not every tick. A button that goes away or is disabled hands its focus somewhere sensible. Checked in a real browser in both themes down to 320px.

**References:**
- TODO.md: Part B first usable version, plan Task 14

## [2026-12-25 00:13] Commit Summary

**Change Type:** Fix
**Scope:** setup, login, sign out

**Summary:**
Buttons that wait for an answer are marked aria-disabled and ignore a second press. A failed sign-in puts focus in the password field.

**Rationale:**
A disabled button loses the focus in a browser.

**Bug Fix Context (if applicable):**
A failed request left the focus on the page.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-25 00:13] Commit Summary

**Change Type:** Fix
**Scope:** setup, login

**Summary:**
Both username fields turn autocorrect and spelling checks off.

**Rationale:**
A username is an identifier, so the keyboard must not rewrite it.

**Bug Fix Context (if applicable):**
Only capitals were turned off.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-25 00:13] Commit Summary

**Change Type:** Fix
**Scope:** setup, login

**Summary:**
The setup and sign-in fields are marked required, and each form says so in one sentence.

**Rationale:**
Where all fields are required one sentence is enough. The app's own messages still do the checking (noValidate).

**Bug Fix Context (if applicable):**
Nothing told a screen reader, or the eye, that a field had to be filled.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-22 21:26] Commit Summary

**Change Type:** Fix
**Scope:** web

**Summary:**
More room between the Sign in button and the forgotten-password help.

**Rationale:**
They ran together.

**References:**
- TODO.md: Part B first usable version, plan Task 14

## [2026-12-22 21:09] Commit Summary

**Change Type:** Feature
**Scope:** web

**Summary:**
Setup and login screens, the signed-in shell with sign out, and routing: setup first, then login, then back to the page that was asked for.

**Rationale:**
Code-based TanStack routes keep Tasks 15 and 16 to adding a route. Return paths are limited to this app's own pages, and a 403 is blamed on the setup code only when the server says so.

**References:**
- TODO.md: Part B first usable version, plan Task 14

## [2026-12-25 00:12] Commit Summary

**Change Type:** Fix
**Scope:** web

**Summary:**
Every answer also sends X-Frame-Options: DENY.

**Rationale:**
For browsers that do not know the content security policy's frame-ancestors.

**Bug Fix Context (if applicable):**
Framing was refused by frame-ancestors only.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-22 21:26] Commit Summary

**Change Type:** Fix
**Scope:** web

**Summary:**
A return path that can't be parsed, such as //, now leads to the start.

**Rationale:**
new URL threw after sign-in had succeeded, which left the person on the login page.

**References:**
- TODO.md: Part B first usable version, plan Task 14

## [2026-12-22 21:26] Commit Summary

**Change Type:** Fix
**Scope:** web

**Summary:**
A missing file under /assets/ is a 404 that is not kept, also for a request that accepts HTML.

**Rationale:**
The app page was answered in its place and marked immutable for a year, so a browser would keep it as that script.

**References:**
- TODO.md: Part B first usable version, plan Task 14

## [2026-12-22 21:07] Commit Summary

**Change Type:** Feature
**Scope:** web

**Summary:**
Set up the React app in web/: api() with error codes, retry of a locked database and safe return paths, generated API types, theme colours with contrast checks, and CI for lint, types, tests, build and audit. FastAPI serves web/dist with a long cache for hashed assets only, keeps unknown /api paths as JSON 404s, and starts with a warning when the app is not built.

**Rationale:**
Few dependencies, pinned and at least a week old. TypeScript 5.9 because openapi-typescript and typescript-eslint do not take 7 yet. No eslint-plugin-jsx-a11y: it does not take ESLint 10, and axe checks cover the screens.

**References:**
- TODO.md: Part B first usable version, plan Task 14

## [2026-12-22 21:37] Commit Summary

**Change Type:** Fix
**Scope:** web

**Summary:**
A library's latest scan is its running one, if it has one, and otherwise its newest.

**Rationale:**
The hourly schedule queues a scan behind a running one, which then hid it: the card said it was waiting, and Cancel scan cancelled the queued one.

**References:**
- TODO.md: Part B first usable version, plan Task 14

## [2026-12-22 21:25] Commit Summary

**Change Type:** Feature
**Scope:** web

**Summary:**
A route that returns the newest scan of each library, with what it could not read.

**Rationale:**
A card must find its scan however many cover jobs or other libraries' scans have come since, which the newest 100 jobs do not promise. Kept off the library answer so that progress ticks are not library changes.

**References:**
- TODO.md: Part B first usable version, plan Task 14

## [2026-12-22 20:59] Commit Summary

**Change Type:** Fix
**Scope:** db

**Summary:**
Migration 0008 writes sqlite_sequence with bound parameters. Editing it is safe because nothing has been released.

**Rationale:**
Semgrep Guardian flags SQL built from strings, although these values were fixed names and an integer.

**References:**
- TODO.md: Part B first usable version, plan Task 13

## [2026-12-22 20:59] Commit Summary

**Change Type:** Fix
**Scope:** web

**Summary:**
The 503 database_busy answer is declared once for every /api route, so it is in the OpenAPI schema.

**Rationale:**
The web app generates its types from the schema, which did not mention the answer.

**References:**
- TODO.md: Part B first usable version, plan Task 13

## [2026-12-22 20:59] Commit Summary

**Change Type:** Fix
**Scope:** scanner

**Summary:**
A scan keeps folded search text only for what its move step needs; every other write uses a cache that is dropped with it.

**Rationale:**
A first scan held the search text of the whole library until it ended.

**References:**
- TODO.md: Part B first usable version, plan Task 13

## [2026-12-25 09:00] Commit Summary

**Change Type:** Refactor
**Scope:** web images

**Summary:**
The image routes describe their errors with coded_errors, as the other routes do.

**Rationale:**
ImageErrorResponse was a second name for the same two fields.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-22 20:38] Commit Summary

**Change Type:** Fix
**Scope:** events

**Summary:**
A dropped stream's connection is aborted. Tests now cover the watched jobs, old unfinished jobs, finished jobs leaving the list, and readings made before a stream.

**Rationale:**
Returning from a stalled response left the socket open: uvicorn logged an error and SIGTERM waited for it. ASGI cannot abort a connection, so the server subclass does.

**References:**
- TODO.md: Part B first usable version, plan Task 13

## [2026-12-22 20:35] Commit Summary

**Change Type:** Fix
**Scope:** catalog

**Summary:**
Progress past the last page is shown on the last page, and kept as stored. A report without reader and sequence keeps the stored pair. A comic and its library are read in one query.

**Rationale:**
A shorter replacement file showed page 7 of 3; a plain save let an older report back in; a library removed between two reads gave a 500.

**References:**
- TODO.md: Part B first usable version, plan Task 13

## [2026-12-22 20:35] Commit Summary

**Change Type:** Fix
**Scope:** web

**Summary:**
A request that finds the database locked gets 503 with the code database_busy and Retry-After, on every route.

**Rationale:**
It was a 500, which gives a client no reason to try again.

**References:**
- TODO.md: Part B first usable version, plan Task 13

## [2026-12-22 20:33] Commit Summary

**Change Type:** Fix
**Scope:** scanner

**Summary:**
Index rows are compared and written in bulk, only where the searched text changed, and what moved comics are searched by is folded before the write lock is taken. 20,000 moved comics hold it 1.3 s by folder rename and 1.8 s by file rename.

**Rationale:**
Indexing comic by comic held the lock 6.7 to 7.0 s, past the 5 s busy timeout, so saving progress failed. The moves stay in one transaction.

**References:**
- TODO.md: Part B first usable version, plan Task 13

## [2026-12-22 20:23] Commit Summary

**Change Type:** Fix
**Scope:** database

**Summary:**
Migration 0008 rebuilds the comic and library tables with AUTOINCREMENT, starting above every id still written down, and makes the search trigger again.

**Rationale:**
SQLite gave the highest removed id to the next row. A comic removed while a scan ran could get a new file's record written over by the returning one.

**References:**
- TODO.md: Part B first usable version, plan Task 13

## [2026-12-22 20:20] Commit Summary

**Change Type:** Fix
**Scope:** catalog

**Summary:**
Migration 0007 carries its own copy of the folding, column list and sort keys.

**Rationale:**
It imported live code, so adding a search column made the upgrade from 0006 fail.

**References:**
- TODO.md: Part B first usable version, plan Task 13

## [2026-12-22 20:01] Commit Summary

**Change Type:** Feature
**Scope:** jobs

**Summary:**
Routes to list, cancel and retry jobs, a server-sent event stream of jobs and libraries, and speed tests at 20,000 comics.

**Rationale:**
One poller reads for all streams and each stream is sent the difference from the latest reading, so a slow reader holds nothing up. The server ends streams on the stop signal, because uvicorn would otherwise wait for them.

**References:**
- TODO.md: Part B first usable version, plan Task 13

## [2026-12-22 20:01] Commit Summary

**Change Type:** Feature
**Scope:** web

**Summary:**
Routes to list, search and group comics, show one, save reading progress and remove the record of a missing comic.

**Rationale:**
A list item carries all a grid cell needs. A progress report may name its reader and count, so that one arriving late is ignored. Removal checks the status in the deleting transaction and never touches a file.

**References:**
- TODO.md: Part B first usable version, plan Task 13

## [2026-12-22 20:01] Commit Summary

**Change Type:** Feature
**Scope:** catalog

**Summary:**
A migration adds the trigram index, title sorting and progress ordering columns, a trigger that removes a comic's index rows, and indexes existing comics. The scanner reindexes in the transaction that changes a comic. The catalog service lists, searches and groups comics and records progress.

**Rationale:**
SQLite reuses row ids, so a trigger (which also fires on the library cascade) is safer than each caller deleting index rows. A never-read record removed by hand during a scan no longer fails it.

**References:**
- TODO.md: Part B first usable version, plan Task 13

## [2026-12-22 20:01] Commit Summary

**Change Type:** Feature
**Scope:** search

**Summary:**
Rules for what of a comic is searched and sorted, how a query is read, and which way a comic is read.

**Rationale:**
Both sides of a search are folded the same way, so case, accents and width never matter. Japanese, Chinese and Korean runs go to a separate substring index. ComicInfo's plain `Yes` is read as right to left.

**References:**
- TODO.md: Part B first usable version, plan Task 13

## [2026-12-22 19:43] Commit Summary

**Change Type:** Fix
**Scope:** images

**Summary:**
A djxl version that could not be asked for is asked for again, not noted as "unknown" for the life of the process. Two comments are put right.

**Rationale:**
Found by the Task 12 review.

**References:**
- TODO.md: Part B first usable version, plan Task 12

## [2026-12-25 09:00] Commit Summary

**Change Type:** Fix
**Scope:** images

**Summary:**
A file found to have changed loses its cached pages and remembered page sizes.

**Rationale:**
Cached pages are keyed by the fingerprint on record, which the changed file may no longer have.

**Bug Fix Context (if applicable):**
Only an edit noticed partway through a read dropped the cache, so later requests were served the old pages as the file.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-22 19:31] Commit Summary

**Change Type:** Fix
**Scope:** images

**Summary:**
A djxl killed from outside, or stopped for want of temporary room, is a passing failure with the usual increasing waits, given up after five times. The djxl version is noted with a failed cover.

**Rationale:**
Neither says anything about the comic, yet both marked its cover unreadable for good.

**References:**
- TODO.md: Part B first usable version, plan Task 12

## [2026-12-22 19:29] Commit Summary

**Change Type:** Fix
**Scope:** images

**Summary:**
Animated and layered JPEG XL files are refused from jxlinfo's header, one djxl runs at a time per process, its address space limit is 1.5 GiB, and a scan waiting for it can be cancelled.

**Rationale:**
djxl holds every frame: a 61 KB file took 1.4 GB and three together 4.2 GB. Comic pages are stills.

**References:**
- TODO.md: Part B first usable version, plan Task 12

## [2026-12-22 19:28] Commit Summary

**Change Type:** Fix
**Scope:** web

**Summary:**
uvicorn gives open requests three seconds at shutdown before cancelling them, then closes the image service, which stops the programs.

**Rationale:**
It waits for requests before calling close(), so SIGTERM with a hung program took as long as the program did, past Docker's ten seconds. A response still being sent after three seconds is cut off.

**References:**
- TODO.md: Part B first usable version, plan Task 12

## [2026-12-22 18:52] Commit Summary

**Change Type:** Feature
**Scope:** images

**Summary:**
JPEG XL pages and covers are decoded with libjxl's djxl (BSD-3-Clause). The size is read with jxlinfo and checked against the conversion limit first; both run without a shell on a temporary file, with a timeout and, on Linux, address space, CPU and output limits, and are killed on close. Without them the pages stay placeholders. CI installs libjxl-tools.

**Rationale:**
Pillow can't read JPEG XL and the Python decoders are GPL, need NumPy, or lack an arm64 wheel. Debian ships libjxl-tools for both our architectures, the route already used for unar.

**References:**
- TODO.md: Part B first usable version, plan Task 12

## [2026-12-22 18:34] Commit Summary

**Change Type:** Fix
**Scope:** images

**Summary:**
close() kills a running unar, so shutdown does not wait for a hung one, and is safe to call again. An unpack nobody waits for gives way when another with a request can't start. Large pages are drawn on a thread of their own.

**Rationale:**
Shutdown took 59 s with a hung unar, two unwatched CB7 unpacks delayed a third comic by 8 s, and large pages held every drawing thread while waiting their turn.

**References:**
- TODO.md: Part B first usable version, plan Task 12

## [2026-12-22 18:30] Commit Summary

**Change Type:** Fix
**Scope:** images

**Summary:**
PageCache.put says whether there was no room or the write failed. A failure is forgotten after 60 s or the next stored file. A cache folder that can't be read is skipped at start. Bad pages are remembered for 200 comics rather than 200 pages. A docstring named PAGE_WIDTHS, which does not exist.

**Rationale:**
After one ENOSPC a comic was read a page at a time until restart, and a comic with over 200 bad pages kept rereading them.

**References:**
- TODO.md: Part B first usable version, plan Task 12

## [2026-12-22 18:29] Commit Summary

**Change Type:** Fix
**Scope:** images

**Summary:**
Out of memory, a locked database, a failing or slow unar and unknown errors are noted as passing (cover_failed) and retried after 60 s, doubling up to an hour. The note of a damaged cover names the decoder, so an upgrade retries it. MemoryError is no longer reported as a damaged comic.

**Rationale:**
Each of these wrote the permanent comic_unreadable note and lost the cover for good.

**References:**
- TODO.md: Part B first usable version, plan Task 12

## [2026-12-22 18:27] Commit Summary

**Change Type:** Fix
**Scope:** images

**Summary:**
Pages over 40 MP are not resized (the original is served) or converted (placeholder). A strip too tall for a JPEG is served as it is.

**Rationale:**
A 65 KB CBZ holding a 200 MP BMP cost 2.2 GB in the web process. Measured peaks at 40 MP are now 270 to 450 MB, one large image at a time.

**References:**
- TODO.md: Part B first usable version, plan Task 12

## [2026-12-22 18:27] Commit Summary

**Change Type:** Fix
**Scope:** images

**Summary:**
A page with no checksum in the index (folders, some RARs) is compared with what the fingerprint was made from, for pages and for the cover job.

**Rationale:**
A folder file edited in place keeps the folder's size and mtime, so new bytes were served as immutable under the old fingerprint.

**References:**
- TODO.md: Part B first usable version, plan Task 12

## [2026-12-22 18:25] Commit Summary

**Change Type:** Refactor
**Scope:** images

**Summary:**
Split application/images.py into drawing (image_drawing), errors (image_errors), the file behind a comic (comic_files), the cover job (cover_job) and the service (images). No behaviour change.

**Rationale:**
The module had grown to 865 lines covering both processes; review asked for the split before further fixes.

**References:**
- TODO.md: Part B first usable version, plan Task 12

## [2026-12-22 18:08] Commit Summary

**Change Type:** Feature
**Scope:** images

**Summary:**
Cover, page list and page routes; one shared unpack per comic; resizing to fixed widths; a shipped placeholder; a worker job for missing covers.

**Rationale:**
Pages unpack once on two threads and each request waits only for its own page. JPEG q90 4:4:4 with Lanczos for resized pages. JXL pages are placeholders: no suitable licensed decoder.

**References:**
- TODO.md: Part B first usable version, plan Task 12

## [2026-12-22 18:08] Commit Summary

**Change Type:** Feature
**Scope:** page cache

**Summary:**
A size-limited, least-recently-used cache of pages on disk, one folder per comic.

**Rationale:**
The files are the index, so it survives restarts. Comics in use are never removed; a full disk or a too-large page means nothing is stored rather than an error.

**References:**
- TODO.md: Part B first usable version, plan Task 12

## [2026-12-22 18:08] Commit Summary

**Change Type:** Feature
**Scope:** jobs

**Summary:**
enqueue can keep only the newest N queued jobs of a kind.

**Rationale:**
Cover jobs asked for by fast scrolling must not pile up; a dropped one is asked for again if still on screen.

**References:**
- TODO.md: Part B first usable version, plan Task 12

## [2026-12-25 09:00] Commit Summary

**Change Type:** Fix
**Scope:** scan

**Summary:**
A scan holds the library's root folder from before it is listed, and stops as offline if another folder is at the root, or a root that is a link leads elsewhere, before a batch is written or comics are taken as gone. Tests for the checks made while files are read.

**Rationale:**
The open folder keeps its file number from being reused; a link is resolved again, as the folder first opened may be untouched.

**Bug Fix Context (if applicable):**
A share that dropped onto a folder with a comic of its own passed the last check, so comics could be marked missing, or replaced by what lay under the mount point.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-22 17:51] Commit Summary

**Change Type:** Fix
**Scope:** scanner

**Summary:**
A known path that fails to read, and whose size or time differ from the record, has lost its comic for matching. The fuzz now repeats faults for several scans where the comic can be read elsewhere. Documented that a stream of new unreadable files can keep postponing changed paths.

**Rationale:**
Only damaged files counted as having lost their comic. Matching size and time are taken to be the same file, so a change of permission moves nothing.

**Bug Fix Context:**
02 renamed to 03 with an unreadable new 02: on the second scan 03 became a new comic, and the new 02 took the old progress once readable.

**References:**
- TODO.md: Part B first usable version, plan Task 11

## [2026-12-22 17:39] Commit Summary

**Change Type:** Docs
**Scope:** CLAUDE.md

**Summary:**
Status, the scanner fuzz command and the scanning rules that are easy to break.

**Rationale:**
The file asks to be updated as tasks land.

**References:**
- TODO.md: Part B first usable version, plan Task 11

## [2026-12-22 17:39] Commit Summary

**Change Type:** Test
**Scope:** scanner

**Summary:**
Seeded random rename chains, swaps, new, copied, deleted, damaged, arriving and unreadable files, with stopped scans; then every record must be on its own file and every progress on its own pages.

**Rationale:**
30 trials in about 2 seconds. Turning off any one of the five rules added in this round makes it fail.

**References:**
- TODO.md: Part B first usable version, plan Task 11

## [2026-12-22 17:36] Commit Summary

**Change Type:** Fix
**Scope:** images

**Summary:**
Covers have a 40 megapixel decode limit, applied after JPEG draft; images over 16 megapixels are decoded one at a time; shrinking comes before converting and turning.

**Rationale:**
Pages may be far larger than anything worth decoding for a 300x450 cover. A comic over the limit stays present without a cover, and the log says which.

**Bug Fix Context:**
Four comics each holding an 800 KB 14000x14000 RGBA PNG took a scan to 13.4 GB; the same four now peak at 114 MB.

**References:**
- TODO.md: Part B first usable version, plan Task 11

## [2026-12-22 17:33] Commit Summary

**Change Type:** Fix
**Scope:** scanner

**Summary:**
A new file is matched first against comics that left their path in this scan, then against those already missing; exactly one in the first that has any. While a file is unread, a vanished comic with a missing twin is not marked yet. Design spec, plan Task 11 and CLAUDE.md say the new rule.

**Rationale:**
The owner approved this change to the move rule on 2026-12-22.

**Bug Fix Context:**
An older missing copy made a later rename of the other copy a new comic, leaving its progress behind.

**References:**
- TODO.md: Part B first usable version, plan Task 11

## [2026-12-22 17:31] Commit Summary

**Change Type:** Docs
**Scope:** migrations

**Summary:**
Reworded a comment in migration 0006.

**Rationale:**
upgrade() already turns foreign keys off, so a rebuild would not have deleted comics, as the comment and the previous entry's rationale said. The column is dropped in place because that is simpler.

**References:**
- TODO.md: Part B first usable version, plan Task 11

## [2026-12-22 17:31] Commit Summary

**Change Type:** Fix
**Scope:** scanner

**Summary:**
A scan stores which comics are waiting and marks the approved ones; others are asked about again if the rule needs it. Migration 0006 replaces the approved count with id lists.

**Rationale:**
Dropped the old column in place: a batch rebuild of the library table would cascade-delete its comics. pending_missing stays a number in the API.

**Bug Fix Context:**
A count let a different set of as many comics be marked without asking.

**References:**
- TODO.md: Part B first usable version, plan Task 11

## [2026-12-22 17:29] Commit Summary

**Change Type:** Fix
**Scope:** scanner

**Summary:**
The cover and read failure log lines name the file relative to the library.

**Rationale:**
Without it a log line could not be traced to a comic.

**References:**
- TODO.md: Part B first usable version, plan Task 11

## [2026-12-22 17:29] Commit Summary

**Change Type:** Fix
**Scope:** scanner

**Summary:**
A rename or type change keeps locked values that came from the name. Names are read again for every comic of the old type, including those about to be read.

**Rationale:**
A damaged comic ignores what its read gives, so leaving it out of the pass meant it was never re-derived.

**Bug Fix Context:**
Locked filename values were dropped with the rest; a comic that stayed damaged kept values for the old library type.

**References:**
- TODO.md: Part B first usable version, plan Task 11

## [2026-12-22 17:27] Commit Summary

**Change Type:** Fix
**Scope:** scanner

**Summary:**
While a new or changed file cannot be read, a changed path whose old content was not found elsewhere is left alone. Files that were the same way at the last finished scan are not waited for. Migration 0005 remembers them.

**Rationale:**
What was not read is only recorded in the last transaction, so a stopped scan cannot make a file look old. A file that stays unreadable delays updates by one scan at most.

**Bug Fix Context:**
a renamed to b, another comic put at a, and b unreadable once: the new comic at a took a's progress for good.

**References:**
- TODO.md: Part B first usable version, plan Task 11

## [2026-12-22 17:27] Commit Summary

**Change Type:** Fix
**Scope:** scanner

**Summary:**
A once-good comic whose file is now damaged can be matched like a vanished one; the damaged path gets its own UNREADABLE record. With no match it is kept as before.

**Rationale:**
An unchanged size and time across two scans was taken as proof of damage, but a stalled copy looks the same.

**Bug Fix Context:**
02 renamed to 03 with a new 02 stuck part copied: the new 02 inherited the old one's progress.

**References:**
- TODO.md: Part B first usable version, plan Task 11

## [2026-12-22 17:26] Commit Summary

**Change Type:** Fix
**Scope:** scanner

**Summary:**
A held path now waits if either the new content or its own comic is in doubt, and the doubt spreads along the chain.

**Rationale:**
Deferring one link of a chain while applying the others gave comics away: the deferred original ended up MISSING with its progress.

**Bug Fix Context:**
Only the new content's fingerprint was checked against the unsettled set.

**References:**
- TODO.md: Part B first usable version, plan Task 11

## [2026-12-22 17:22] Commit Summary

**Change Type:** Refactor
**Scope:** scanner

**Summary:**
Move find_comics and its helpers to application/listing.py.

**Rationale:**
Listing a library is a job of its own and scanning.py had grown large. No behaviour change.

**References:**
- TODO.md: Part B first usable version, plan Task 11

## [2026-12-22 17:12] Commit Summary

**Change Type:** Fix
**Scope:** scanning

**Summary:**
A damaged file that is still changing keeps holding back its content's new home, not just on the first scan. Its size and time are now stored as last seen.

**Rationale:**
A file that stays the same is taken to be damaged, so a good copy of it is not held for ever.

**Bug Fix Context:**
A copy still arriving at a renamed comic's old name on two scans let the renamed file be imported as new, and the progress then stayed with the wrong pages.

**References:**
- TODO.md: Part B first usable version, plan Task 11

## [2026-12-22 17:08] Commit Summary

**Change Type:** Feature
**Scope:** worker

**Summary:**
The worker runs scans, and queues one for every library at start and every scan_interval_minutes.

**Rationale:**
The schedule runs on the heartbeat thread, so it needs no thread of its own.

**References:**
- TODO.md: Part B first usable version, plan Task 11

## [2026-12-22 17:08] Commit Summary

**Change Type:** Feature
**Scope:** scanning, libraries

**Summary:**
The scan job: lists, reads changed files four at a time, follows moved comics by fingerprint, and marks comics missing last. Adds confirm-missing and migration 0004.

**Rationale:**
Anything that could be wrong about a comic waits for one final transaction, after the library is checked again. A comic whose file another now has keeps its record under a path no file can have.

**References:**
- TODO.md: Part B first usable version, plan Task 11

## [2026-12-22 17:08] Commit Summary

**Change Type:** Feature
**Scope:** images

**Summary:**
Covers: the first page as a 300x450 WebP, opened only as a page format, within the pixel limit, stored by fingerprint in one step.

**Rationale:**
Task 12 serves and remakes them with the same functions.

**References:**
- TODO.md: Part B first usable version, plan Task 11

## [2026-12-22 17:08] Commit Summary

**Change Type:** Feature
**Scope:** domain

**Summary:**
Rules for what a scan should change: what to read, what vanished, which comic moved where, and when marking comics missing needs the user's word.

**Rationale:**
Plain functions, so the riskiest decisions are tested without disk or database.

**References:**
- TODO.md: Part B first usable version, plan Task 11

## [2026-12-22 16:58] Commit Summary

**Change Type:** Fix
**Scope:** comicinfo

**Summary:**
ComicInfo.xml may declare any ISO 8859 or Windows-125x encoding.

**Rationale:**
They are plain tables, so allowing them runs no slow codec.

**Bug Fix Context:**
Only ISO 8859-1 and Windows-1252 were accepted, so metadata in other alphabets was dropped.

**References:**
- TODO.md: Part B first usable version, plan Task 11

## [2026-12-22 16:58] Commit Summary

**Change Type:** Fix
**Scope:** archives

**Summary:**
A RAR fingerprint takes a repeated page's size and CRC from the file it repeats, without unpacking it.

**Rationale:**
Same value as before, and no time budget is spent on it.

**Bug Fix Context:**
A RAR with more than 64 MiB of different repeated pages could run out of its 300 s budget and be refused.

**References:**
- TODO.md: Part B first usable version, plan Task 11

## [2026-12-22 16:58] Commit Summary

**Change Type:** Fix
**Scope:** storage

**Summary:**
A walk now notices a dropped nested share even when the folder under the mount point mirrors one on the share.

**Rationale:**
Each folder is compared against the devices of all folders above it, not only its parent's.

**Bug Fix Context:**
The old check compared with the parent only, which was itself on the share's device.

**References:**
- TODO.md: Part B first usable version, plan Task 11

## [2026-12-25 09:00] Commit Summary

**Change Type:** Docs
**Scope:** library storage docs

**Summary:**
Says where LocalStorage is used without storage_for, and why.

**Rationale:**
There is no record to give storage_for before a library exists, and no second backend to shape a factory by.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-22 16:53] Commit Summary

**Change Type:** Fix
**Scope:** storage, libraries

**Summary:**
A forced unmount at the final check is now StorageUnavailable rather than a raw OSError; a dropped mount below the root is told by the folder being back on its parent's device; a folder swapped mid-walk is reported as changed; a read-only probe leftover says read-only; links into hidden folders and to names that aren't UTF-8 are refused.

**Rationale:**
The nested-mount check uses devices only, so an empty folder on a file system that forgets inode numbers can't fail every scan.

**Bug Fix Context:**
After a forced unmount the mount point can still be read but the held descriptor can't, and that call was outside the error handling.

**References:**
- TODO.md: Part B first usable version, plan Task 10

## [2026-12-22 16:48] Commit Summary

**Change Type:** Fix
**Scope:** libraries

**Summary:**
A new library is stored as the folder its path leads to, hidden and system folders are refused, and the file system is asked about overlap inside the write lock only if the libraries changed meanwhile. TODO.md notes for the README that overlapping host mounts can't be detected.

**Rationale:**
The stored path is the one that was checked, and a slow share can't hold the database locked.

**Bug Fix Context:**
Overlap checks ran under the write lock, and a link retargeted during an add could leave the stored path leading somewhere unchecked.

**References:**
- TODO.md: Part B first usable version, plan Task 10

## [2026-12-22 16:48] Commit Summary

**Change Type:** Fix
**Scope:** storage

**Summary:**
A walk ends normally only if every folder stayed the same one while it was examined; folders are opened a name at a time without following links; the write test writes bytes, and a test file it can't remove is named and not added to.

**Rationale:**
Folders are compared by device and file number while held open, and by device alone where a file system renumbers them, so a doubtful listing is refused rather than read as removed files.

**Bug Fix Context:**
A share that unmounted mid-folder looked like files vanishing, so the walk returned a partial list, which a scan would have taken for removals.

**References:**
- TODO.md: Part B first usable version, plan Task 10

## [2026-12-22 16:41] Commit Summary

**Change Type:** Fix
**Scope:** libraries tests

**Summary:**
The test for overlap with a library that is away now keeps the library away on a file system that ignores case.

**Rationale:**
Recreating the same folder under another case brought the old one back on macOS, so the test never reached the comparison it was for.

**References:**
- TODO.md: Part B first usable version, plan Task 10

## [2026-12-22 16:40] Commit Summary

**Change Type:** Feature
**Scope:** libraries, storage, web

**Summary:**
Libraries can be added, renamed, changed between comics and manga, scanned on request and removed, and their folders picked below `/libraries`. A `Storage` interface with a local implementation is the only way to library files. Libraries can't overlap, removing one touches no files and cancels its jobs, and migration 0003 records whether a folder can be written to.

**Rationale:**
Paths are stored relative to the libraries folder, and every use checks that they still lead inside it. Overlap is asked of the file system (same file), so its case rules apply without detecting them, and checked again in the transaction that adds the library. The write test's result is stored, and repeated when a scan is asked for, rather than guessed from permission bits on each listing.

**References:**
- TODO.md: Part B first usable version, plan Task 10

## [2026-12-22 16:36] Commit Summary

**Change Type:** Fix
**Scope:** auth

**Summary:**
The login limiter forgets that it reported a block when it forgets the address, and the login tests are back under their own heading.

**Rationale:**
One `_forget` for both ways a key is dropped, so they can't differ again.

**Bug Fix Context:**
`refund` dropped a key's attempts but not its "block reported" record, so those records could grow without limit.

**References:**
- TODO.md: Part B first usable version, plan Task 9

## [2026-12-22 16:31] Commit Summary

**Change Type:** Fix
**Scope:** auth, web

**Summary:**
Fixes from review: oversized bodies are answered quietly as JSON with the security headers; an untrusted proxy, a block and a refused origin are logged, within bounds; a root path can't get around sign-in; a renewal that fails no longer fails the request; HEAD works on health; login trims the username as setup does; a broken database is logged once; and too many waiting hashes get a 503 that doesn't count as an attempt.

**Rationale:**
The body limit is our own because FastAPI's sits outside user middleware. The guard uses the router's own path function so the two can't disagree. Logs that strangers can trigger are bounded.

**Bug Fix Context:**
FastAPI installs its body limiter outside user middleware, so its 413 had no headers and was logged as an error. The guard removed a root path as a string prefix while the router removes whole segments, so with root_path `/a` the path `/api/zz` skipped sign-in.

**References:**
- TODO.md: Part B first usable version, plan Task 9

## [2026-12-22 16:23] Commit Summary

**Change Type:** Feature
**Scope:** cli, auth

**Summary:**
`tankobox reset-password` reads a new password twice from the terminal, changes it and ends every session, and says so if setup hasn't been done. CLAUDE.md is brought up to date.

**Rationale:**
The password is never an argument, which would show in the process list and shell history, and without a terminal it is refused rather than echoed. One write transaction makes it safe while the server runs.

**References:**
- TODO.md: Part B first usable version, plan Task 9

## [2026-12-22 16:23] Commit Summary

**Change Type:** Feature
**Scope:** auth, web

**Summary:**
The first web code: `create_app`, first-run setup with a code from the log, login and logout with server-side sessions, a health check, and `web.app.run` to serve it with uvicorn. Everything under `/api` needs a session unless listed as public. Adds FastAPI, uvicorn and argon2-cffi, and httpx2 for tests.

**Rationale:**
Protection is middleware rather than a dependency on each route, so a route or mounted app added later is protected by default. Attempts are counted before the password is checked, so simultaneous requests can't pass the limit; the counters are in memory because there is one web process. Forwarded headers are read by Tankobox only, from trusted proxies; uvicorn is told to ignore them.

**References:**
- TODO.md: Part B first usable version, plan Task 9

## [2026-12-22 16:18] Commit Summary

**Change Type:** Refactor
**Scope:** db, jobs

**Summary:**
The write transaction the job queue used is now `write_transaction` in the database module.

**Rationale:**
Setting up the admin account needs the same guarantee: what a transaction reads can't change before it writes.

**References:**
- TODO.md: Part B first usable version, plan Task 9

## [2026-12-22 16:18] Commit Summary

**Change Type:** Feature
**Scope:** logging, worker

**Summary:**
One setup function writes each log record, uvicorn's included, as a JSON line on standard output. The worker uses it, and database errors no longer quote the values of a statement.

**Rationale:**
JSON escaping stops text from outside forging log lines, with only the standard library. Statement values can include password hashes and session hashes.

**References:**
- TODO.md: Part B first usable version, plan Task 9

## [2026-12-22 16:17] Commit Summary

**Change Type:** Feature
**Scope:** settings

**Summary:**
`TANKOBOX_TRUSTED_PROXIES` takes addresses or networks separated by commas, as well as a JSON list, and refuses anything else.

**Rationale:**
Writing JSON in a compose file is error-prone, and a host name or `*` would silently never match.

**References:**
- TODO.md: Part B first usable version, plan Task 9

## [2026-12-25 00:12] Commit Summary

**Change Type:** Docs
**Scope:** plan, job queue

**Summary:**
The plan's interfaces show that heartbeat and finish take the claimed Job, not an id.

**Rationale:**
The claim's worker and attempt count are what keep a worker that lost a job from writing to it.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-22 16:11] Commit Summary

**Change Type:** Fix
**Scope:** jobs, worker

**Summary:**
A worker no longer recovers its own running jobs, heartbeats far in the future count as stale, and a cancelled job that keeps running is logged once. A test now races recovery against finishing in two processes.

**Rationale:**
After the machine sleeps or the clock moves back, a live job could be taken back, or a dead worker look alive. A hung handler otherwise blocks its lane without a sign.

**Bug Fix Context:**
Recovery compared heartbeats in one direction only and included the caller's own jobs.

**References:**
- TODO.md: Part B first usable version, plan Task 8

## [2026-12-22 16:11] Commit Summary

**Change Type:** Fix
**Scope:** jobs

**Summary:**
Progress messages, failed items and reasons are escaped so they can always be stored, and a final progress write that fails is dropped instead of stopping the job from ending.

**Rationale:**
A filename that is not UTF-8 can't be written to SQLite. Escaping at the queue keeps every handler safe.

**Bug Fix Context:**
The final write raised before the job's end state was set, so the job stayed running, was recovered and ran three times.

**References:**
- TODO.md: Part B first usable version, plan Task 8

## [2026-12-22 16:04] Commit Summary

**Change Type:** Feature
**Scope:** jobs, worker

**Summary:**
A job queue in SQLite and a worker that runs it, one thread per lane: claiming, de-duplication, progress, failed items, cancelling, retrying, recovery of jobs whose worker died, and a clean stop on SIGTERM. A migration adds the queue's indexes.

**Rationale:**
Writes take the lock with BEGIN IMMEDIATE, so two processes can't claim or queue the same work twice. A claim is identified by job, worker and attempt, so a worker that was given up on can't change the job. Cancelling marks a running job cancelled at once, which needs no extra column. A handler that does not stop in time has its job queued again, without using up an attempt.

**References:**
- TODO.md: Part B first usable version, plan Task 8

## [2026-12-25 00:12] Commit Summary

**Change Type:** Docs
**Scope:** spec

**Summary:**
The spec says that the files in tests/data cover reading solid and RAR5 archives, not their speed.

**Rationale:**
They were added after the spike.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-25 00:12] Commit Summary

**Change Type:** Docs
**Scope:** archives, RAR

**Summary:**
A test pins that a RAR 2.x cut between files opens as a shorter comic.

**Rationale:**
It is a known limit of the rule for cut archives, not to change unnoticed.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-25 09:00] Commit Summary

**Change Type:** Docs
**Scope:** archive reader docs

**Summary:**
Says that open_comic and the reader can raise ToolError and MissingToolError.

**Rationale:**
A caller has to tell a fault of ours from a damaged comic.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-22 18:52] Commit Summary

**Change Type:** Fix
**Scope:** tests

**Summary:**
The PDF memory test reads VmHWM on Linux instead of ru_maxrss.

**Rationale:**
Linux keeps ru_maxrss across exec, so the subprocess reported the pytest process's peak; it failed in a Linux container once earlier tests had passed 400 MB (382 MB before this work).

**References:**
- TODO.md: Part B first usable version, plan Task 12

## [2026-12-22 15:58] Commit Summary

**Change Type:** Fix
**Scope:** archives

**Summary:**
RAR repeats too large to hold are read by the page-by-page path, one unar run per repeated file, under its time limit.

**Rationale:**
Each had started its own unar with no overall limit.

**References:**
- TODO.md: Part B first usable version, plan Task 7

## [2026-12-22 15:58] Commit Summary

**Change Type:** Fix
**Scope:** archives

**Summary:**
PDF pages are drawn at 200 dpi up to 50 megapixels and 65,500 pixels a side, instead of 4,096 on the longest side.

**Rationale:**
The side cap shrank vertical-scroll pages and spreads far below 200 dpi.

**References:**
- TODO.md: Part B first usable version, plan Task 7

## [2026-12-22 15:58] Commit Summary

**Change Type:** Fix
**Scope:** comicinfo

**Summary:**
Only the usual text encodings are read, and the parser is always given decoded text, so no other codec is ever run.

**Rationale:**
The file chooses the encoding, and punycode is quadratic: a 5 KB CBZ took over a minute and a half of CPU.

**References:**
- TODO.md: Part B first usable version, plan Task 7

## [2026-12-22 15:51] Commit Summary

**Change Type:** Test
**Scope:** archives

**Summary:**
Lying-size and reading tests for every allowed 7Z filter, including the pybcj path.

**Rationale:**
Each method on the allow list should be shown to be bounded, not assumed.

**References:**
- TODO.md: Part B first usable version, plan Task 7

## [2026-12-22 15:49] Commit Summary

**Change Type:** Docs
**Scope:** CLAUDE.md

**Summary:**
Records which 7Z compression methods are read.

**Rationale:**
A later task that reports unreadable comics needs to know this is by design.

**References:**
- TODO.md: Part B first usable version, plan Task 7

## [2026-12-22 15:47] Commit Summary

**Change Type:** Fix
**Scope:** archives

**Summary:**
Page order no longer depends on how accents are stored, and ComicInfo.xml is found beside pages whose names use backslashes.

**Rationale:**
Raw spellings broke ties in the order; both places now split names the same way.

**References:**
- TODO.md: Part B first usable version, plan Task 7

## [2026-12-22 15:47] Commit Summary

**Change Type:** Fix
**Scope:** comicinfo

**Summary:**
A default XML namespace and a declared Shift-JIS encoding are accepted.

**Rationale:**
Both occur in real files; the DOCTYPE refusal still applies.

**References:**
- TODO.md: Part B first usable version, plan Task 7

## [2026-12-22 15:47] Commit Summary

**Change Type:** Fix
**Scope:** archives

**Summary:**
PDF pages are at most 4096 pixels on a side and are saved from PDFium's own bitmap without copies.

**Rationale:**
A 193-megapixel page took over 2 GB; a comic page at 200 dpi is about half of the new cap.

**References:**
- TODO.md: Part B first usable version, plan Task 7

## [2026-12-22 15:47] Commit Summary

**Change Type:** Fix
**Scope:** archives

**Summary:**
ZIP names without the UTF-8 mark are read as UTF-8, then cp932, then cp437; the end record is checked before the index is parsed; and the start-at-the-first-entry rule now applies only to cloud files, local ones being checked for a shifted index.

**Rationale:**
cp437 mojibake changed page order and so the fingerprint, which cannot change after release. Dropping the local check entirely would open a half-copied CBZ as a ZIP stored inside it.

**References:**
- TODO.md: Part B first usable version, plan Task 7

## [2026-12-22 15:45] Commit Summary

**Change Type:** CI
**Scope:** dependencies

**Summary:**
pip-audit ignores exactly GHSA-rr9w-vmjp-9cg9 (CVE-2026-137940), in CI and in the command CLAUDE.md gives.

**Rationale:**
Pillow 13.0.0 is the latest release with no fix, and the advisory is in ImageMath, which Tankobox does not use. Approved by the owner; TODO.md tracks removing it.

**References:**
- TODO.md: Part B first usable version, plan Task 7

## [2026-12-22 15:44] Commit Summary

**Change Type:** Fix
**Scope:** archives

**Summary:**
RAR: repeated pages are let go after their last repeat and the bytes held are capped; reading page by page checks storage once, has a total time limit and stops at the first bad page of a solid archive; unar's output is waited for with selectors. A fault of our own, or use of a closed reader, is no longer reported as a damaged comic.

**Rationale:**
Each was measured or reproduced in review. select() fails above descriptor 1024; in a solid archive every page after a bad one would cost another full unpack.

**References:**
- TODO.md: Part B first usable version, plan Task 7

## [2026-12-22 15:43] Commit Summary

**Change Type:** Fix
**Scope:** archives

**Summary:**
Each 7z unpacking opens its own stream, so reading a page or ComicInfo during read_pages no longer corrupts either.

**Rationale:**
The unpacking thread and the caller shared one file position, which turned good pages into None. The test runs the same interleaving on every format.

**References:**
- TODO.md: Part B first usable version, plan Task 7

## [2026-12-22 15:42] Commit Summary

**Change Type:** Fix
**Scope:** archives

**Summary:**
A 7z's header is read and checked before py7zr sees it: only COPY, LZMA, LZMA2, BZip2 and the delta and BCJ filters are accepted, and the header's size, block count and file count are bounded (Limits.max_index_bytes).

**Rationale:**
py7zr ignores max_length for Zstandard, Deflate and Deflate64, so one block could fill the memory, and it lists every file before anything can be asked of it. Checking per call keeps py7zr's globals untouched.

**References:**
- TODO.md: Part B first usable version, plan Task 7

## [2026-12-22 15:39] Commit Summary

**Change Type:** Refactor
**Scope:** tests

**Summary:**
Split the archive tests by format, with shared helpers in tests/archive_support.py.

**Rationale:**
Review asked for it; one file had passed 1000 lines. No test changed.

**References:**
- TODO.md: Part B first usable version, plan Task 7

## [2026-12-22 15:30] Commit Summary

**Change Type:** Fix
**Scope:** build

**Summary:**
Pin py7zr to the exact version.

**Rationale:**
The CB7 reader turns off py7zr's per-file checksum test and asks whether an archive is solid through parts py7zr does not document, so an upgrade must be deliberate.

**References:**
- TODO.md: Part B first usable version, plan Task 7

## [2026-12-22 15:29] Commit Summary

**Change Type:** Feature
**Scope:** infrastructure/archives

**Summary:**
Read RAR comics, completing the supported formats. Closing a reader now stops any unfinished unpacking.

**Rationale:**
rarfile reads the index and uncompressed files; unar unpacks the rest to a pipe, once for a whole comic, with an idle time limit. A partly copied RAR is refused by the rule from the spike. rarfile is pinned because the rule, the headers and the Blake2 check use parts it does not document, and its comment unpacking is turned off as it starts a program with no time limit. Archives of several parts are refused.

**References:**
- TODO.md: Part B first usable version, plan Task 7

## [2026-12-22 15:21] Commit Summary

**Change Type:** Feature
**Scope:** infrastructure/archives

**Summary:**
Read 7Z and PDF comics through a seekable stream.

**Rationale:**
py7zr pushes data into writers, so it runs on a thread that hands over one file at a time: a solid CB7 is unpacked once, in bounded memory, with nothing written to disk. Its own checksum test is turned off and done per file, so one bad page does not hide the rest. PDF pages are rendered under one lock, and a PDF is fingerprinted by its own bytes because rendering changes between PDFium versions.

**References:**
- TODO.md: Part B first usable version, plan Task 7

## [2026-12-22 15:19] Commit Summary

**Change Type:** Feature
**Scope:** infrastructure/archives

**Summary:**
Read ZIP comics and image folders, chosen by the file's first bytes.

**Rationale:**
A ZIP is accepted only if its first entry is at offset 0, because Python opens a ZIP found behind other data. Only stored and deflated entries are read, since Python unpacks the other methods without bound. Storage failures are remembered by the stream wrapper, as zipfile reports them as a bad file.

**References:**
- TODO.md: Part B first usable version, plan Task 7

## [2026-12-22 15:18] Commit Summary

**Change Type:** Feature
**Scope:** infrastructure

**Summary:**
Parse ComicInfo.xml, and add the shared reader types (limits, errors, fingerprint, page order).

**Rationale:**
The XML is untrusted: a DOCTYPE is refused outright, which stops external and expanding entities with the standard library alone, so no new XML dependency is needed.

**References:**
- TODO.md: Part B first usable version, plan Task 7

## [2026-12-22 15:13] Commit Summary

**Change Type:** Fix
**Scope:** domain

**Summary:**
Ignore a folder volume that belongs to a total or range naming a whole set, let a file's own bracketed volume beat the folder's, and read "c001c002" as chapter 1.

**Rationale:**
A folder such as "v01-10" or "全34巻" describes the set, so using it gave every file inside the same wrong volume. An unknown volume is better than a wrong one. A marker after the dash counts only when the number before it has one, so a numbered title beside a single volume is not taken for a range.

**References:**
- TODO.md: Part B first usable version, plan Task 6

## [2026-12-22 15:11] Commit Summary

**Change Type:** Fix
**Scope:** domain

**Summary:**
Fix a crash sorting negative fractions, stabilise page order for dotted, bracketed and zero-padded names, and read more volume and issue forms: folder volumes, manga bracket and unspaced numbers, negative and suffixed issues. Ranges and "c2c" notes are no longer misread.

**Rationale:**
Page order feeds Task 7's fingerprints, so it has to be settled before anything is stored. A manga number written straight after Japanese text counts as a chapter, like other bare numbers; a bracketed one counts as a volume only when the name has no other number.

**References:**
- TODO.md: Part B first usable version, plan Task 6

## [2026-12-22 15:07] Commit Summary

**Change Type:** Feature
**Scope:** domain

**Summary:**
Parse metadata from comic paths, order pages naturally and rank metadata by source.

**Rationale:**
Names are read with flat patterns that run in linear time, because they are untrusted. Full-width forms are narrowed one character for one, so series names keep their original spelling. Locked fields never change, and only a file value that disagrees with a user or plugin value is a conflict.

**References:**
- TODO.md: Part B first usable version, plan Task 6

## [2026-12-22 15:07] Commit Summary

**Change Type:** Feature
**Scope:** dev dependencies

**Summary:**
Add Hypothesis, pinned in uv.lock, for property tests.

**Rationale:**
Filenames are untrusted and open-ended, so examples alone don't cover them. Hypothesis is MPL-2.0 and used only in tests.

**References:**
- TODO.md: Part B first usable version, plan Task 6

## [2026-12-22 15:01] Commit Summary

**Change Type:** Docs
**Scope:** .gitignore, CLAUDE.md

**Summary:**
Ignore `/data/`, which holds private sample comics and the kit for making RAR test files, and say how to treat it.

**Rationale:**
Keeps working files beside the project without risking them in a public repository. The rule is anchored to the root so `tests/data/` stays tracked.

**References:**
- TODO.md: Part B first usable version

## [2026-12-22 15:00] Commit Summary

**Change Type:** Docs
**Scope:** CLAUDE.md

**Summary:**
Describe the commands that now exist and how database changes are made.

**Rationale:**
Later tasks start from this file, so it has to separate what exists from what is planned.

**References:**
- TODO.md: Part B first usable version, plan Task 5

## [2026-12-22 15:00] Commit Summary

**Change Type:** Feature
**Scope:** CI

**Summary:**
Add separate jobs for ruff check, ruff format, mypy, pytest with coverage and pip-audit, on pull requests and on pushes to main and develop.

**Rationale:**
Actions are pinned by commit and the token can only read. The audit checks the hashed export of uv.lock, so it covers exactly what is installed. The test job installs unar so RAR tests run.

**References:**
- TODO.md: Part B first usable version, plan Task 5

## [2026-12-22 15:00] Commit Summary

**Change Type:** Fix
**Scope:** build

**Summary:**
Keep ruff and pytest out of the data/ folder at the top of the repository.

**Rationale:**
It holds private comics and test kits. tests/data/ stays included.

**References:**
- TODO.md: Part B first usable version, plan Task 5

## [2026-12-22 14:59] Commit Summary

**Change Type:** Feature
**Scope:** domain, infrastructure, migrations

**Summary:**
Add the core enums, the SQLite engine (WAL, foreign keys, 5 s busy timeout), the schema with its first migration and the FTS5 search table, and a test that keeps domain/ free of outside imports.

**Rationale:**
upgrade() runs in one BEGIN IMMEDIATE transaction with foreign keys off and checked afterwards: sqlite3 would otherwise commit each schema change on its own, and a later table rebuild would delete the rows that reference the table. Times go through a type that requires a zone and stores UTC. The wheel carries migrations/ inside the package.

**References:**
- TODO.md: Part B first usable version, plan Task 5

## [2026-12-22 14:57] Commit Summary

**Change Type:** Feature
**Scope:** config

**Summary:**
Add Settings, read from TANKOBOX_* variables, with the container paths, port 8080 and hourly scans as defaults. Empty variables are ignored and impossible ports or intervals are refused.

**Rationale:**
pydantic-settings gives typed, validated values. TANKOBOX_TRUSTED_PROXIES is a JSON list, which is the library's own format for lists.

**References:**
- TODO.md: Part B first usable version, plan Task 5

## [2026-12-22 14:56] Commit Summary

**Change Type:** Feature
**Scope:** build, cli

**Summary:**
Set up the Python project: uv with a locked dependency set, the src layout, the tankobox entry point, and ruff, mypy, pytest and coverage settings.

**Rationale:**
Hatchling builds the package because a later commit has to place the migrations, which live outside src, inside the wheel. The entry point only prints help until later tasks add commands.

**References:**
- TODO.md: Part B first usable version, plan Task 5

## [2026-12-25 09:00] Commit Summary

**Change Type:** Docs
**Scope:** TODO, review comments

**Summary:**
TODO.md gets one entry for the answers to the review comments on the pull requests.

**Rationale:**
Each fix goes into the pull request it answers, so no pull request of their own holds the plan.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-25 00:12] Commit Summary

**Change Type:** Docs
**Scope:** plan, RAR

**Summary:**
Review Focus 2 names the one cut RAR that opens as a shorter comic.

**Rationale:**
RAR 2.x writes no end marker, so no rule can tell such a cut from a whole archive.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-25 00:12] Commit Summary

**Change Type:** Docs
**Scope:** spec and spike findings

**Summary:**
The spec's pass statement and the cloud spike's sign-in answer say only what was run, and name what is left.

**Rationale:**
Solid and RAR5 speed, the iCloud two-factor step and a Google sign-in were never exercised.

**References:**
- TODO.md: Review comments on the pull requests

## [2026-12-22 14:54] Commit Summary

**Change Type:** Docs
**Scope:** docs/superpowers, TODO.md, CLAUDE.md

**Summary:**
Apply the plan changes approved at the Part A checkpoint: detect half-copied CBRs, add `read_pages`, make covers during scans, match moves before asking about missing comics, allow comics with no fingerprint yet, set the grid decisions, use comics only in Task 2, and list what later plans must handle.

**Rationale:**
The spikes measured things the plan had assumed. Settling them before Part B avoids rework in Tasks 5, 7, 11 and 12.

**References:**
- TODO.md: Part A spikes, Part B first usable version
- docs/spikes/

## [2026-12-22 14:48] Commit Summary

**Change Type:** Docs
**Scope:** docs/spikes

**Summary:**
Tidy the Part A findings: state when format detection costs a request, require a zero header offset before accepting a ZIP, add a no-entries check to the cut-CBR rule, put "read all pages" on every format, note what Task 2 must allow for, and update TODO status.

**Rationale:**
Review found an inaccurate condition and two checks that would have let wrong files through.

**References:**
- TODO.md: Part A spikes, Tasks 1-4

## [2026-12-22 14:44] Commit Summary

**Change Type:** Docs
**Scope:** docs/spikes

**Summary:**
Correct the cloud reading findings: the first scan is about 3 to 4 hours, not 3, depending on whether format detection costs one more request; `Storage.source(disk_path)` can stay; listing times are tied to `--checkers 4`; add what moves cost and the limits of the format count and the samples.

**Rationale:**
Review found an omitted request in the estimate, an unsupported interface change and unstated conditions.

**References:**
- TODO.md: Part A spikes, Task 4

## [2026-12-22 14:40] Commit Summary

**Change Type:** Docs
**Scope:** docs/spikes

**Summary:**
Record the cloud reading spike: iCloud Drive honours range requests through rclone, a first scan of the library is estimated at about 3 hours and 7-11 GiB, the sign-in survived a restart, and Google sign-in needs Tankobox to handle the redirect or a pasted address.

**Rationale:**
Plan 2 depends on whether cloud reading works without downloading whole files. The findings also list changes for the storage interface, the scan schedule and encryption of sign-in details.

**References:**
- TODO.md: Part A spikes, Task 4

## [2026-12-22 14:06] Commit Summary

**Change Type:** Docs
**Scope:** docs/spikes

**Summary:**
Correct the KCC and CBR findings: replace the end-marker rule with a tested one, state that most partial CBR copies open without error, restate the RAR test file options, specify the stream unpack checks, and fix units and ratios.

**Rationale:**
Review showed the blanket rule would reject valid old comics and that several statements were untested, incomplete or mislabelled.

**References:**
- TODO.md: Part A spikes, Task 3

## [2026-12-22 13:58] Commit Summary

**Change Type:** Docs
**Scope:** docs/spikes

**Summary:**
Record the KCC and CBR spike: `unar` is usable for reading; KCC works in the image after adding PySide6-Essentials, but cannot open CBR with only `unar` and `7zip`.

**Rationale:**
Task 7 needs the RAR tool confirmed and Task 12 the unpacking cost. The findings also list what the plan should change: truncated CBR detection, RAR test files and a way to unpack once.

**References:**
- TODO.md: Part A spikes, Task 3

## [2026-12-22 13:44] Commit Summary

**Change Type:** Docs
**Scope:** docs/spikes

**Summary:**
Correct the cover-grid findings: real cell widths and enlargement, the limits of the sharpness comparison, the open thumbnail choice, and several wording errors.

**Rationale:**
Review found claims that the code and raw results did not support.

**References:**
- TODO.md: Part A spikes, Task 1

## [2026-12-22 13:44] Commit Summary

**Change Type:** Fix
**Scope:** .gitignore

**Summary:**
Restore the carriage return in the `Icon` and `.HFS+ Private Directory Data` ignore patterns.

**Rationale:**
An earlier text-mode edit turned the carriage returns into line feeds, which split both patterns.

**Bug Fix Context:**
The file was rewritten with newline translation. It was repaired with a byte-level edit.

**References:**
- TODO.md: Part A spikes, Task 1

## [2026-12-22 13:41] Commit Summary

**Change Type:** Docs
**Scope:** docs/spikes

**Summary:**
Record the cover-grid spike: pass, row overscan 4, 300x450 WebP thumbnails, and what Tasks 12 and 15 need.

**Rationale:**
Later tasks take their grid and thumbnail settings from these measurements.

**References:**
- TODO.md: Part A spikes, Task 1

## [2026-12-22 12:23] Commit Summary

**Change Type:** Docs
**Scope:** Repository

**Summary:**
Add project guidance and tracking files, record the latest design and plan edits, and extend .gitignore.

**Rationale:**
The work needs its rules and tracking files on `develop` before any spike starts. The `lib/` and `lib64/` ignore rules are now anchored to the root so that `web/src/lib/` is not hidden.

**References:**
- TODO.md: Part A spikes
