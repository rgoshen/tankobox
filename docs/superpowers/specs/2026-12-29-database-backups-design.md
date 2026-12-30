# Back up and restore the database: design

**Revised 2026-12-29:** gaps G1 to G15 of the audit closed. Each fix is marked, and listed at the end.

**Issue:** 106. **Status:** approved by Rick on 2026-12-29, with the recommended answers. Points marked **(call)** are the author's choices, not Rick's. Replaces section 7.9 of the main design. Today the only backup is by hand.

## What changes for you

- **Before an upgrade** changes the database, Tankobox keeps a copy of it. If the new version is no good, you can go back.
- **Every day** it makes a backup, and you can make one yourself at any time.
- **To restore**, pick a backup in the app and press Restore. Tankobox restarts by itself. If the app won't start, one command does the same.
- You need to do nothing for this. Backups are in `config/backups`, and never hold comics or cloud sign-in details.

**It would be a failure if** a restore left a damaged or half-old database, an upgrade went ahead with no way back, or backups stopped and nobody was told.

**Not part of this:** backing up covers, a schedule to set, sending backups elsewhere, and restoring one library or comic. A backup on the same disk does not help when the disk fails, so the page says to download one now and then.

## What people see

A new page, "Backups", linked from the foot of the home page beside the version **(call)**:

```
Backups
Tankobox backs up its database every day and before each upgrade. Your comics are not in it.
Backups are on the same disk as Tankobox. Download one now and then and keep it elsewhere.

[Back up now]

Today, 03:15          Daily                      47 MB   [Download] [Restore…]
27 Dec 2026, 18:02    Before the upgrade from 0.2.0    46 MB   [Download] [Restore…]
26 Dec 2026, 09:40    Made by you                46 MB   [Download] [Restore…]
```

Restore opens a window: "Restore the backup of 27 Dec 2026, 18:02? Reading progress, edits and libraries go back to how they were then. What you did since is lost, but the present state is backed up first. Your comic files are not changed. Tankobox will be away for a moment." Then **Restore** and **Cancel**.

While it runs: "Restoring… This page comes back by itself." Afterwards: "Restored the backup of 27 Dec 2026, 18:02", or why not, with nothing changed.

| When | Words |
|---|---|
| Made by a newer version | "Made by a newer Tankobox. Update Tankobox to use it." No Restore button |
| Damaged | "This backup is damaged and can't be used." |
| Disk full | "There is not enough room for a backup. Free some space on the disk that holds `config`." |
| Another backup is being made [G12] | "A backup is being made already. Try again in a moment." |
| Tankobox isn't back after 5 minutes [G8] | "Tankobox is not back yet. Its log says why." |
| The newest daily backup is over two days old | One line on the page and on the home page, with the reason if it is known **(call)** |

Whether a backup is damaged is found when Restore is pressed, not in the list: checking 25 files each time would take seconds [G8].

## How a copy is made

`VACUUM INTO` writes to a new file ending in `.part`, made first with permission 0600. The copy is checked, and only then gets its real name.

| | Time, size | Beside a writer | For and against |
|---|---|---|---|
| **`VACUUM INTO` (recommended)** | 76 to 78 ms, 46.7 MB | 82 ms | One file, with nothing deleted left in it. **Fails on a damaged database**, so damage is noticed. Somewhat slower |
| Backup API, one step | 46 to 48 ms, 47.9 MB | 49 ms | Fastest. Copies damage without a word |
| Backup API, 100 pages a step | 50 to 54 ms, 47.9 MB | **Not done after 12 s** | SQLite's example for a busy database, but starts again whenever another process writes |
| Copying the files | Not measured | Not safe | Needs Tankobox stopped, as today |

**Measured** on a generated database of 20,000 comics with long summaries, credits and history (47.9 MB; 24.1 MB with the timing test's short fields), on an Apple M5 Max with SQLite 3.53.1. The writer was another process, changing 20 comics every 5 ms. None of its writes failed, and beside the first two none took over 1 ms.

With 459 MB, `VACUUM INTO` took 0.64 s beside the same writer, again with no write over 1 ms, and the `-wal` file grew to 2 MB. So the 5 s busy timeout is not at risk: a copy only reads, and in WAL mode readers do not block writers. Memory stayed at 18 MB. A quick check of the copy took 103 ms and a full one 161 ms. Compressing with zstd made it 12 MB in 90 ms, but the invented text repeats itself, so real ones shrink less. Backups stay uncompressed at first **(call)**: any SQLite tool opens them.

**A check alone is not enough.** A copy that was stopped half way passes SQLite's own check, as an empty database. So Tankobox also looks for its own tables and version, and a `.part` file is never listed.

**A copy is flushed to the disk before it counts [G2].** SQLite does that for `VACUUM INTO` only with some settings, so Tankobox does it itself: the file, the rename, then the folder. No upgrade starts before that.

**One backup at a time [G12].** Whoever makes one holds a lock on a file in `backups`. "Back up now" answers that one is being made; the daily job tries again an hour later. A name that is taken, in the same second, gets `-2`.

## When, where and how many

| Kind | When | Made by | Kept |
|---|---|---|---|
| Daily | When the newest is over a day old, or dated in the future. Looked at each hour, also at start | A job in the worker's long lane | 14 |
| Before an upgrade | At start, only if the database is about to change | `tankobox serve`, before web and worker | The newest from each of the last 3 database versions |
| Before a restore | During each restore | The same | 3 |
| Made by you | "Back up now" | The web process, while you wait | 5 |

- **Kinds are counted apart (call).** With "the newest 14" of all, daily ones would push out the one from before an upgrade in two weeks.
- **One for each database version,** so that an upgrade that keeps failing, with Docker starting it again each minute, can't push out useful ones.
- **Where:** `/config/backups`, permission 0700, given to `PUID` at start. It may be a mounted disk: `entrypoint.sh` stays on one disk when it hands over `/config`, so it must hand over this folder by itself as well [G7]. A link is refused, as for the page cache.
- **Names:** `2026-12-29T031500Z_daily_0.3.0_0015.db`: UTC time, kind, the Tankobox version that used it, and the database version. Each start notes the Tankobox version in the `setting` table; before that it is `unknown`. Other files are not listed or removed. A backup put back by hand under its own name is listed.
- **Clearing** happens only after a new backup has succeeded, and never removes the one that is being restored. Leftover `.part` files, and the `-journal` beside them, are removed at start, when nothing is being written.
- **Room:** no backup starts unless the disk has room for the database and 100 MB more **(call)**. A restore needs room for **two** copies, the present state and the new database, and looks at each disk if `backups` is on another [G13]. At 20,000 comics, all of the above come to about 1.2 GB.

### If the backup before an upgrade fails

**The upgrade does not go on (recommended).** Nothing has changed, so the old version still works. The log says in one line why, and that putting the old version back on the `image` line works too. Docker tries again until it succeeds. Each cause has its own words [G5]:

| Cause | What the log says to do |
|---|---|
| No room | How much is needed, and on which disk |
| `backups` can't be written, or is a link | Which folder, and the command that puts it right |
| The database is damaged | Do not upgrade it. Restore a backup, or go back to the old version |
| Not finished after 10 minutes **(call)** | The copy was stopped, as the disk is very slow or not answering |

## What is in a backup, and what a restore does with it

| In the database | After a restore |
|---|---|
| Libraries, comics, details, progress, history | As in the backup |
| Account and sign-ins (only hashes) | **Stay as they are now.** A password changed since is not undone, and you stay signed in. If it can't be read, the backup's account is used and everyone is signed out (Rick's choice, 2026-12-29) [G3] |
| Jobs and folder checks | Emptied. A scan of every library starts at once |
| Comics waiting to be confirmed as missing, those already confirmed, and the files the last scan could not read | Emptied [G4]. An old "yes" must not mark comics missing today, and an old note of a bad file must not stop a scan from waiting for it |
| The highest comic, library and folder check ids | The higher of the two, so that no id is used again [G10] |

**Comics that moved since:** every library is marked **just moved** (from #93). The first scan then follows comics by their pages, never gives a record's progress to other pages found at its path, and asks about everything that is gone. That is what a restore needs, as files may have changed for weeks.

**Covers and cached pages** are not in the backup. They are named by fingerprint, so none can be wrong, and a missing one is drawn again.

**Cloud sign-in details** will be kept outside this database, as the main design says. Plan 2 must keep to that.

## Restoring, step by step

The web process and the command only write a small request, `/config/restore.json`. `tankobox serve` looks for it each second and at each start, and does the work itself, as only then is nothing else using the database. **There is one way to restore, however it is asked for.**

1. The app checks the backup, writes the request and answers.
2. `serve` stops the web and worker processes, as it does now for `docker stop`. **If any part of one can't be killed, the restore is cancelled [G1].** Today that is only a warning.
3. It checks the backup in full: not damaged, a Tankobox database, not from a newer version.
4. It backs up the present state.
5. It copies the backup to `tankobox.db.restoring`, and upgrades **the copy**.
6. In the copy it makes the changes in the table above, and notes the number of the request. Then it switches the copy to `journal_mode=delete`, closes it, checks that no `-wal` is beside it, and flushes it to the disk [G2].
7. It switches the **present** database to `journal_mode=delete` too, waiting at most 2 s, and closes it. That empties `-wal` into it and removes `-wal` and `-shm`. **SQLite refuses this while anything else has the database open, and then the restore is cancelled [G1].**
8. It renames the copy over `tankobox.db`, one step that either happens or does not, and flushes the folder.
9. It writes down the result, removes the request and starts web and worker.

All that can fail is done to a copy, before step 8. A refusal or a full disk removes the request, says why, and starts Tankobox as it was. **Docker's restart rule is not needed,** as the container never stops.

**This comes before the upgrade at start [G3].** An old version can't upgrade a newer database, and stops at it, so it must look for a request first.

**Why step 7 is not only a checkpoint [G1].** Emptying the `-wal` was tried while another process had the database open: SQLite reported success. Changing the journal mode was refused. `reset-password` is such a process, so it also refuses to run while there is a request.

**Why the copy is closed first [G2].** Upgrading it gives it a `-wal` of its own. Renamed without that, it gave "disk I/O error".

**Step 7 matters.** A backup renamed beside the old `-wal` was tried: SQLite mixed the two and the result was "malformed".

**If the present database is damaged,** step 4 copies it and its `-wal` as they are to `backups/damaged-<time>` instead, removes `-wal` and `-shm`, and the restore goes on. The copying is done once for each request, so that a repeat can't replace it with less. The newest is kept. Step 7 can't be asked of a damaged database, so there step 2 alone says that nothing else is using it.

### If the power fails

| Stopped after | On disk | At the next start |
|---|---|---|
| A backup half written | The database, untouched; a `.part` file | It is removed. The next backup is made when due |
| Backup before an upgrade made, or half of the upgrade | The old database, as an upgrade is one transaction, and the backup | The backup is replaced by a new one, and the upgrade runs |
| 1 to 3: requested, stopped, checked | The present database and the request | The restore starts from the beginning |
| 4: present state kept | Also its backup, named after the request | The same. That backup is replaced, not added to |
| 5 to 7: copy made, present database closed | Also `tankobox.db.restoring` | It is removed, and the restore starts from the beginning |
| 8: renamed | The restored database and the request | The database holds the request's number, so only the request is removed |

A request is tried three times. Then it is dropped, and Tankobox starts with the present database and says so. Otherwise one that runs out of memory would keep it from ever starting. The tries are counted in the request, before step 2. `docker stop` before step 8 ends a try without counting it; from step 8 on, the restore is finished first [G11].

**Tried** with a prototype outside the repository: a restore of a backup two database versions old, ended dead after each of 11 points, then started again. All 11 came to the same database. A damaged and a newer backup changed nothing. A damaged present database was replaced. With 47.9 MB and no upgrade needed, the work took 0.3 s, without stopping and starting the processes. Tried again on 2026-12-29 with step 7 as it is now, and with the approvals emptied: the same at all 11 points.

### The routes [G8]

| Route | Answers | Refusals, by code |
|---|---|---|
| `GET /api/backups` | Each backup: name, time, kind, version, size, whether this version can use it. Also whether the daily one is late and why, and the result of the last restore | – |
| `POST /api/backups` | 201, the new backup | 409 `backup_running`, 507 `disk_full`, 500 `backup_failed` |
| `GET /api/backups/{name}/file` | The file, `no-store`, as a download | 404 |
| `POST /api/backups/{name}/restore` | 202, the number of the request | 404, 409 `restore_running`, 409 `backup_damaged`, 409 `backup_newer`, 507 `disk_full` |

The result can't be in the database, which is replaced. `serve` writes it to `/config/restore-result.json`: the number, the backup, and either that it worked or a code for why not. The page asks for the list every 2 s until it has the result with its number. If everyone was signed out, that is the sign-in page, and the result shows after it.

### When the app can't start, or to go back to an older version

```bash
docker compose run --rm tankobox tankobox restore
docker compose up -d
```

It lists the backups, asks which, and writes the request. `tankobox restore NAME` does not ask. With Tankobox running, `docker compose exec tankobox tankobox restore` works too. Like `reset-password`, it becomes the owner of the database first.

After a bad upgrade: put the old version back on the `image` line, then run the same and choose "Before the upgrade from …". Started without that, an old version now fails with a long error, again and again. It will say in one line that a newer Tankobox upgraded this database, and give the command. **Until the command exists, in pull request 3, that line points to the guide instead [G6].**

The backup made in step 4 then comes from the newer version. The old one lists it, but can't use it. The account is kept if its two tables, `admin` and `session`, have the columns this version knows. Otherwise the backup's is used and everyone is signed out, and the result says so [G3].

**Version 0.2.0 has no such command.** The guide gives the way by hand: stop, move `tankobox.db`, `-wal` and `-shm` aside, copy the backup to `tankobox.db`, start. Done by hand, libraries are **not** marked just moved. The guide says what that means: a comic renamed since is still followed, but another comic put at its name since takes its progress [G15].

### On a new machine [G9]

The guide gets these steps: start Tankobox once and stop it, copy the backup into `config/backups` under its own name, run the command above, start. As there is no account yet, the backup's is used, so you sign in with the old password. The libraries folder must be mounted as before; if a library is elsewhere now, it shows as offline, and "Change folder" puts it right.

**The guide's own `tar` command** leaves out `config/backups` as it does the cache, or it would grow by up to 1.2 GB [G14].

## Security

- **Who:** only the signed-in admin; the routes are protected by default, and changes need the `X-Tankobox` header. The command needs access to the container.
- **Which file:** a route takes a name, matches it against the pattern and the listing, and never takes a path.
- **Download:** a backup holds titles, folder names and the password's hash (Argon2). The page says to keep it private. Titles are never logged.
- **Uploading is left out of the first version (recommended).** The file can be put in `config/backups`. Uploading would need more than the 64 KiB body limit, written straight to disk, with a limit on size and room. It would also hand SQLite a file made by anyone: Debian fixed two memory faults in SQLite's full-text search, which we use, in June 2026.
- **Every backup is still treated as doubtful:** full check first, `trusted_schema` off, and only known database versions.

## What changes in the code

- **`application/backups.py`** with a port (kinds, names, what is due, what is removed), and **`infrastructure/backup_files.py`** (copying, checking, swapping).
- **`supervisor.py`:** the backup before an upgrade, the request, and stopping that says whether everything is gone. **`entrypoint.sh`:** the backup folder. **`cli.py`:** `restore`. **`worker/main.py`:** the daily job, with a schedule apart from the scans', which can be days apart. The heartbeat only queues it, as a slow copy there would make the worker look dead.
- **API:** list, make, download, restore. **Web app:** the page, the window, the line on the home page. **No migration.**
- **Documents:** user guide, README, section 7.9, `CLAUDE.md` with `AGENTS.md`.

**Other ways to restore:** ending the container and letting Docker start it is simpler, but leaves it stopped for anyone with no restart rule. Writing the backup into the open database needs no swap, but fails on a damaged one, and the worker would go on with jobs that no longer exist.

## Tests

- **Rules, with no disk:** what is due and removed, a clock moved back, names.
- **With real databases:** a copy beside a writer; damage; a full disk; an unknown version; the account, ids, jobs, approvals and marks after a restore; **another process that has the database open, which must cancel it**; an old version restoring over a newer database; two backups at once; `docker stop` in the middle; the first scan after files were moved, swapped and deleted. A process killed at each point of upgrade and restore, as in the prototype.
- **In the container** (read-only, four capabilities): owner and permissions; a database one version old gets a backup; restore from the app and by command, with the container not restarted; a full `/config` on a small tmpfs; `backups` on a disk of its own.
- **In the browser:** the whole restore, by keyboard, with no accessibility faults.

## Building it

Small pull requests to `develop`, the most valuable first **(call)**:

1. **The backup before an upgrade,** the clear message in an old version (which points to the guide), and going back by hand in the guide. **It can go out alone and early.** It needs no page, route or migration.
2. Daily backups, and the page with the list, "Back up now", Download and the warning.
3. Restoring at start, and the command.
4. Restoring from the page.

## The other two designs

- **#96 (progress and unreadable files)** has a migration, so it is merged after pull request 1. It adds one more list for a restore to empty, beside the unreadable files: the names the last scan had to leave out. After a restore, comics that are gone are kept apart from what is at their names, and its new button joins them where they are the same.
- **#98 (PNG pages)** is merged after both. Its upgrade reads many files again. It has a new database version, so a backup is made before it. A restored older backup goes through its upgrade again, so that must depend on nothing outside the database, and accept covers already named by the new fingerprints.
- **Order:** all three issues are built at the same time, each in its own worktree. They are merged in this order: pull request 1, then #96, then #98, with 2 to 4 beside them.

## Decisions for Rick

| | Recommended | Instead |
|---|---|---|
| 1. The backup before an upgrade fails | **Stop.** For: never an upgrade with no way back. Against: Tankobox is down until there is room or the old version is put back, and only the log says why | Go on with a warning. For: it starts. Against: the warning is seen too late |
| 2. How many are kept | **14 daily, 3, 3 and 5, by kind.** For: the way back from an upgrade stays. Against: up to 25 files, about 1.2 GB at 20,000 comics | The newest 14 of all, as first written. For: simple, about 0.7 GB. Against: daily ones push out the ones that matter |
| 3. The password after a restore | **The present one, when it can be read** (Rick, 2026-12-29). For: you stay signed in, and an old password never comes back. Against: not everything goes back | The backup's. For: exactly the old state. Against: everyone is signed out, and a password you replaced works again |
| 4. Uploading a backup in the first version | **No.** For: much less to protect. Against: on a new machine, a file must be copied into `config/backups` | Yes. For: all of it in the browser. Against: a fifth pull request, and the risks above |
| 5. Release pull request 1 before #98 is merged | **Yes.** For: people have a way back before an upgrade that can't be undone. Against: one more release | Together. For: one release. Against: its first real use is the upgrade that matters most |

All five were decided by Rick on 2026-12-29, as recommended.

## Not checked

- **The image's own SQLite,** Debian's 3.46.1. Also a NAS, a slow disk, Docker Desktop's shared folders, and whether `VACUUM INTO` needs room in `/tmp` there.
- **A real power cut.** Processes were killed, which does not show what a disk loses. The backup before an upgrade, and a stop while a damaged database is being replaced, were reasoned through and not tried.
- **Real libraries,** and how long an upgrade of one takes. If a restore takes over 90 s, the health check says unhealthy. Docker does nothing about that by itself, but another tool may restart the container; the restore then starts again.
- **The Docker commands above,** which were not run.

**Found on the way, for an issue of its own:** SQLite had a rare fault in WAL mode, "WAL-reset", that can damage a database two processes write to. It is fixed in 3.51.3, 3.50.7 and 3.44.6. The changelog of Debian's 3.46.1 does not name the fix. One more reason for copies that notice damage.

**Sources:** SQLite on [VACUUM](https://www.sqlite.org/lang_vacuum.html), [backup](https://www.sqlite.org/backup.html), [WAL](https://www.sqlite.org/wal.html), [corruption](https://www.sqlite.org/howtocorrupt.html) and [untrusted files](https://www.sqlite.org/security.html); Python's [sqlite3](https://docs.python.org/3.14/library/sqlite3.html); Docker's [restart policies](https://docs.docker.com/engine/containers/start-containers-automatically/).

## Revision changelog

| Gap | Summary | Where closed |
|---|---|---|
| G1 | A restore is cancelled unless nothing else has the database open | Restoring, steps 2 and 7 |
| G2 | Copies are closed, checked and flushed before they count | How a copy is made; Restoring, steps 6 and 8 |
| G3 | A request comes before the upgrade; the present account is kept when it can be read | Restoring; What is in a backup; When the app can't start |
| G4 | Old approvals and notes of unreadable files are emptied | What is in a backup |
| G5 | Each cause of a failed backup has its own words, and a time limit | If the backup before an upgrade fails |
| G6 | Pull request 1 points to the guide, not to a command that comes later | When the app can't start; Building it |
| G7 | A disk mounted at `backups` is handed over too | When, where and how many |
| G8 | Routes, codes and how the result is shown | The routes; What people see |
| G9 | Restoring on a new machine | On a new machine |
| G10 | Folder check ids are not used again | What is in a backup |
| G11 | When a try is counted, and `docker stop` | If the power fails |
| G12 | One backup at a time, and two in one second | How a copy is made |
| G13 | Room for two copies | When, where and how many |
| G14 | The guide's `tar` leaves backups out | On a new machine |
| G15 | What restoring by hand does not do | When the app can't start |
