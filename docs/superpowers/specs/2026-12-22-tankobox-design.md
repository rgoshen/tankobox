# Tankobox design

The name joins *tankōbon* (a collected manga volume) and *longbox* (a comic storage box). Date: 2026-12-22. Status: approved by Rick on 2026-12-22, including cloud storage (section 7.10).

Items marked **(call)** were chosen by the author of this document, not by Rick. Everything else was agreed in conversation.

## 1. Intent

Rick wants a comic and manga library manager in the spirit of [ComicRackCE](https://github.com/maforget/ComicRackCE) that works on Mac and Linux. ComicRackCE is Windows-only. Tankobox is a new web app, hosted in a Docker container and used from a browser. It is written from scratch.

What sets it apart from reading servers such as Kavita and Komga is managing the collection: organizing files, fixing metadata and converting formats. Reading is included but kept simple at first.

## 2. Goals, non-goals and anti-goals

**Goals for version 1**

- Run from one Docker image on Intel/AMD and ARM machines.
- Let the user choose where their comic and manga libraries live: folders on their computer, or cloud storage they connect inside the app after creating their account.
- Browse, search and read comics and manga.
- Built in: library organizer, bulk metadata editing, duplicate finder, smart lists, database backup, CBR/CB7 to CBZ repack.
- A plugin system, with two bundled plugins: a format converter and Comic Vine metadata.

**Non-goals for version 1**

- Running old ComicRack plugins or importing a ComicRack database.
- Desktop or mobile apps, multiple user accounts, OPDS, device sync.
- Plugins that draw their own screens, such as info panels or thumbnail overlays.
- Webtoon (continuous scroll) reading. **(call)**
- EPUB as a library format. It is a converter output only. **(call)**

**Anti-goals: these would make it a failure even if it works**

- Losing, corrupting or silently changing a user's comic files.
- Treating an unplugged drive or an expired cloud sign-in as "the user deleted everything".
- Shipping a shared Comic Vine key, or ignoring Comic Vine's limits.

## 3. Constraints

- Docker only exposes folders the user shares with the container. The app cannot browse the rest of the host. Cloud connections don't have this limit.
- iCloud has no public API for this. [rclone's connection](https://rclone.org/iclouddrive/) needs the main Apple password and a two-factor code, must be renewed every 30 days, and offers no checksums.
- Google Drive needs each user to [create their own client ID](https://rclone.org/drive/#making-your-own-client-id), because rclone's shared one is being retired during 2026.
- Shared folders keep the host's file ownership, so the container user must have matching permissions.
- Comic Vine's [terms](https://comicvine.gamespot.com/api/) allow non-commercial use only, forbid competing products and ask for a link back. They support 200 requests per resource per hour and may temporarily block rapid bursts. Tankobox must therefore stay free and non-commercial.
- KindleGen for Linux is a 32-bit Intel program. It cannot run natively on ARM.
- No code is copied from ComicRackCE. Its README says it was decompiled from a closed-source app.

## 4. Approaches considered

| Approach | Trade-off | Outcome |
|---|---|---|
| **Python (FastAPI) + React/TypeScript** | Slower for heavy work, so it needs a worker process. KCC and ComicTagger are both Python, so one language covers the server and both plugins. | **Chosen by Rick** |
| C# (ASP.NET Core) + React | Faster, but Python is still needed in the image for KCC and ComicTagger. | Rejected |
| TypeScript (Node) throughout | One language for server and UI, but Python is still needed. | Rejected |
| Desktop app (Avalonia) | Native feel, but needs a separate installer per system. | Replaced by the web app |

Plugins: **separate programs exchanging JSON** were preferred over modules loaded into the server. They can be written in other languages, can be cancelled, and cannot crash the app.

Cloud storage:

| Approach | Trade-off | Outcome |
|---|---|---|
| **Connect inside the app, using rclone** | Works on Mac and Linux without storing the whole library locally. More work, and slower on first use. | **Chosen by Rick** |
| Use a folder the cloud service syncs to the computer | Simple and fast, but needs disk space for everything and is set up outside the app. | Still works, as an ordinary local folder |
| Mount the cloud drive inside the container | Needs extra container privileges. | Rejected |

## 5. Architecture

One container runs two processes from one codebase **(call)**, plus rclone once a cloud connection exists:

- **Web:** FastAPI serves the API and the built React app.
- **Worker:** runs scans, thumbnails, file changes, backups and plugin jobs.
- **rclone (MIT):** a pinned version that talks to cloud services. It listens only inside the container and needs a password generated at each start.

All library access goes through one storage interface: list, check, open for reading at any position, and later write, move and trash. Local folders and cloud connections each implement it, so scanning, reading and organizing don't care which is used.

They share a SQLite database, which also holds the job queue. No Redis or other service is needed. **(call)** If either process dies, it is restarted; if it keeps failing, the container exits so Docker can restart it.

Code is layered so the rules can be tested without FastAPI, SQLite or a real disk:

- **Domain:** comics, libraries, naming templates, smart-list rules, match results.
- **Application:** use cases such as "preview organize" and "apply metadata".
- **Infrastructure:** database, archives, filesystem, plugin runner, HTTP.

The application layer depends only on interfaces it owns: it imports nothing from infrastructure and no database library ([ADR 0001](../../adr/0001-application-ports.md), decided by Rick on 2026-12-22). The web, worker and command-line code build the real implementations. `tests/unit/test_layers.py` checks this.

**Container folders**

| Path | Contents |
|---|---|
| `/config` | Database, settings, thumbnails, backups, third-party plugins. Must be on a local disk, not a network share. |
| `/libraries/<name>` | One mount per shared host folder. |
| `/output` | Optional mount for converted files. |

The container runs as a non-root user set by `PUID` and `PGID`. **(call)**

## 6. Data model

- **Cloud connection:** name, service, status (connected, sign-in needed, unreachable), last checked. Sign-in details are kept apart from the main database.
- **Library:** name, type (comics or manga), location (local, or a cloud connection), root path, status (online or offline), organizer template, "write metadata to files" switch.
- **Comic:** library, relative path, format, size, modified time, page count, content fingerprint, file status (present, missing, unreadable).
- **Metadata:** the `ComicInfo.xml` fields, plus the source of each field and whether it is locked. Sources rank: user edit, applied plugin result, file, filename. A lower source never replaces a higher one. A field the user edits is also locked, which stops plugins changing it. **(call)**
- **Reading progress:** last page, finished, last read date.
- **Match proposal:** a plugin's suggested matches and field values for one comic, waiting for review, plus the user's choice.
- **Smart list**, **Job**, **File change journal**, **Plugin** (settings and enabled state), **External ID** (for example a Comic Vine issue ID and link), **Admin account**, **Session**.

**Content fingerprint (call):** a hash over the size and CRC32 of each image in page order, read from the archive's index. It survives renames, metadata writes and repacking, so a moved comic keeps its history. PDFs and image folders use a hash of file contents. For cloud files that would need a full download, the fingerprint is calculated when the comic is first downloaded; until then a move is recognized by the service's checksum, where there is one. iCloud has none, so a CBR or PDF moved there before it was ever downloaded is treated as a new comic.

If two present files share a fingerprint they are separate comics and count as duplicates. A new file is treated as a move only when exactly one comic with that fingerprint left its path in this scan, or, if none did, when exactly one comic with that fingerprint was already missing. A comic waiting to be confirmed as missing counts as having left in this scan. Two or more new files with the same fingerprint are never a move.

## 7. Features

### 7.1 First run and libraries

1. The container log prints a one-time setup code. The user enters it in the browser and creates the admin account. This stops someone else on the network claiming a new install. **(call)**
2. Next the user chooses where a library is: **On this computer** or **Cloud storage**. More libraries and connections can be added later in settings.
   - **On this computer** opens a folder picker limited to `/libraries`. A library can be any folder below it, or all of it.
   - **Cloud storage** starts section 7.10, then opens the same folder picker for that service.
3. For each library they choose comics or manga. Manga defaults to right-to-left reading; `ComicInfo.xml` can override it per comic.
4. Setup tests reading and writing. A read-only library is allowed, with features that change files disabled and the reason shown.

If nothing is mounted, the local option shows the exact compose lines to add; cloud storage still works. Libraries may not overlap. Removing a library removes its records after confirmation, never its files.

A library's folder can be changed later, from its card: the folder picker opens again, and a quick check counts how many of the library's comics sit in the chosen folder — how many were found, how many were not (they keep their progress and show as missing), and how many files are no known comic — before the switch is offered. The switch is one transaction: overlap is checked again, the root path changes, comics not found are recorded as confirmed so the following scan does not ask again, the library is marked as just moved, and a scan is queued. Reading progress survives, because a comic is recognised by its fingerprint, not by its path.

### 7.2 Scanning

- Formats: CBZ/ZIP, CBR/RAR, CB7/7Z, PDF and folders of images.
- Scans run on demand and on a schedule, hourly by default for local libraries. Cloud libraries need a longer interval, set in plan 2, because listing alone took about 4 minutes in the spike. File-change events are not relied on because shared folders may not deliver them. **(call)**
- Unchanged files (same size and modified time) are skipped.
- Metadata comes from `ComicInfo.xml`, then the filename for empty fields. A scan never overwrites user edits or applied plugin results, and a field missing from the file never clears a stored value.
- **Image folders (call):** a folder counts as a comic when it directly holds at least three images, no comic files and no subfolders with images. So a `cover.jpg` beside CBZ files is ignored, and a folder of chapter folders becomes one comic per chapter. In version 1 they can be read and tagged, but not moved, trashed or repacked.
- **Manga numbering (call):** volume and chapter are separate fields, stored in `ComicInfo.xml` as `Volume` and `Number`. In manga libraries `v03` is read as a volume and `c021` as a chapter; either can be absent. Sorting is by volume then chapter, with chapters that have no volume last. In comics libraries the number is the issue.
- **Offline protection (call):** if the root is unreadable, or is empty when it previously held comics, the library is marked offline and nothing else changes. If more than 20% of a library's comics (and at least 10) vanish in one scan, the user must confirm before they are marked missing. When the root has moved rather than gone away, the card offers to move the library to its new folder, and the comics found there keep their progress.
- Missing comics keep their metadata and progress until the user removes them.
- A damaged file is marked unreadable with its reason. It does not stop the scan.

### 7.3 Browsing and search

- Cover grid and list view, both virtualized, with sorting and grouping by series.
- Search covers series, title, number, publisher, creators, characters, tags and filename.
- **Smart lists** save rules that match all or any conditions, with one level of nested groups. Conditions depend on the field: text (is, contains, starts with, is empty), number and date (equals, before/less, after/greater, between), and state (read, unread, in progress, missing metadata). Lists update live.

### 7.4 Reader

Single page, double page and right-to-left modes; fit width, fit height and zoom; keyboard, click and swipe navigation; next pages preloaded; position saved. In double-page mode the cover and wide pages are shown alone. Pages are sized for the screen by the server.

### 7.5 Metadata editing

- Edit one comic or many. In bulk edits, only fields the user changes are touched.
- Find and replace on chosen fields, as plain text or a regular expression with a time limit.
- Every bulk change has a preview.
- The database is the source of truth, so it is updated first. If the library's switch is on (the default), a job then writes a copy to `ComicInfo.xml`. While that write is queued or has failed, scans don't read metadata from the file.
- **Only CBZ files are written to.** CBR, CB7, PDF and image folders keep metadata in the database, and the UI says so and offers a repack where possible. **(call)**
- Unknown elements in an existing `ComicInfo.xml` are preserved.
- If another program changed the file's metadata, fields that came from the file or filename are updated. Where it disagrees with a user edit or applied plugin result, the stored value stays and the comic is flagged so the user can choose.

### 7.6 Library organizer

- Renames and moves files within a library using a template, for example `{publisher}/{series} ({year})/{series} #{number:3}`.
- Manga libraries get their own default template using volume and chapter. **(call)**
- Optional sections disappear when their field is empty. A missing required field sends the comic to "needs attention" and leaves it in place.
- Names are cleaned to be valid on Mac, Linux and Windows shares, including reserved names and length limits. Issue numbers such as `1.5`, `½` and `10AU` are kept.
- **Always previewed.** The preview lists every old and new path and flags conflicts. Existing files are never overwritten; a conflict is skipped unless the user picks a numbered suffix.
- At apply time each file is rechecked. If it changed after the preview, it is skipped and reported.
- Files that aren't comics are left alone. Folders are removed only if the move left them empty.

### 7.7 Duplicate finder

- **Exact:** same fingerprint.
- **Likely:** same series, volume, number (issue or chapter) and format type, or the same Comic Vine ID.
- Shown side by side with size, page count, resolution and format. The user decides; nothing is selected for removal by default.
- Removed files go to a `.tankobox-trash` folder in the same library. They stay until the user empties it. Scans ignore this folder. **(call)**

### 7.8 Repack to CBZ

Repacks CBR and CB7 without changing image data. The new file is checked against the original's fingerprint. The comic's record, edits, matches and progress move to the CBZ, and the original goes to the trash folder, where it stays until the user empties it. **(call)** The user can choose to keep the original in place; it then becomes a separate comic and shows up as a duplicate.

### 7.9 Backup

The database is backed up daily, before upgrades, and on demand, using SQLite's online backup. The newest 14 are kept. **(call)** Restore is done from the UI: it checks the file, backs up the current state, then restarts. Backups cover the database and settings, not comic files.

### 7.10 Cloud storage

**Connecting**

1. The signed-in user picks a service and answers its questions in the app. No terminal is needed.
2. Tankobox tests the connection, then shows the folder picker.
3. The user chooses a folder, and comics or manga, as for a local library.

- **Services in version 1 (call):** iCloud Drive first, because Rick's comics are there, then Google Drive. Others that rclone supports, such as Dropbox, OneDrive and S3, can follow using the same screens.
- **iCloud Drive:** asks for the Apple Account email, password and two-factor code. The screen says plainly that this is the main Apple password and why an app-specific one won't work. A reminder appears 5 days before the 30-day sign-in runs out.
- **Google Drive:** guides the user through creating a client ID, then signs in on Google's own page. If Google can't return to Tankobox directly, the user pastes the final address back.
- **Sign-in details** are encrypted on disk with a key from a Docker secret, or a generated key file in `/config` if none is given. They are never shown again, logged, given to plugins or included in database backups. The app explains that anyone who can read all of `/config` could recover them when the generated key is used.
- **Disconnecting** deletes the sign-in details and cached files, never anything in the cloud. Its libraries go offline and keep their metadata.

**Reading**

- A scan lists files first, so the library appears quickly. Covers and metadata fill in afterwards, starting with what is on screen.
- For CBZ, only the index, `ComicInfo.xml` and cover are downloaded. CBR, CB7 and PDF may need the whole file.
- Opening a comic downloads it to a cache with progress shown. The cache is 20 GB by default, adjustable, and drops the least recently read first. **(call)**
- A comic can be marked **Keep offline**; it doesn't count as least recently read.
- Requests respect the service's limits and slow down when asked.
- Two files with the same name in one folder, which Google Drive allows, are shown as separate comics and flagged.

**When something goes wrong**

- An expired sign-in shows "Sign in again", an unreachable service shows "Offline". In both cases nothing is marked missing, and cached comics stay readable.
- A scan that can't list every folder changes no comic's status.

**Changing files:** see section 8. Until that arrives, cloud libraries are read-only.

## 8. Changing files safely

Every feature that touches a comic file uses one shared service:

1. Write the change to the journal as planned.
2. Create new content as a temporary file in the destination folder.
3. Reopen it and check that the fingerprint matches.
4. Replace the original with an atomic rename, keeping permissions.
5. Update the file's path and details in the database, then mark the journal entry done.

- **Cloud files (call)** can't be replaced in one step, so the new file is uploaded under a temporary name and checked. The original is then moved to `.tankobox-trash` and the new file renamed.
  - The check uses the service's checksum. iCloud has none, so the file is downloaded again and compared.
  - Moves within one connection use the service's own move. Moves between locations are copy, check, then trash.
  - The preview warns that changes also appear on the user's other devices.
- Moves on one filesystem are renames. Across filesystems they are copy, verify, then delete.
- Only one job can change a given comic at a time.
- On startup, unfinished journal entries are completed or rolled back by checking what is on disk.
- Free space is checked first. A failure on one file does not stop the rest of the batch.
- **Undo (call)** works per batch for 90 days and covers organizer moves, trash, repacks and metadata changes.
  - Undoing metadata restores values, locks and Comic Vine IDs, and rewrites `ComicInfo.xml` if that switch is on.
  - A move can still be undone after Tankobox has written metadata, because the fingerprint is unchanged. Undo is refused for a comic whose pages changed, whose old path is taken, or whose trashed file was emptied.
  - Undoing an older metadata batch skips fields changed again since, and lists them.

## 9. Jobs

- States: queued, running, waiting (for a rate limit), done, done with errors, failed, cancelled.
- Jobs show progress and per-comic results, survive restarts and can be cancelled between comics. Failed items can be retried.
- Interactive work (thumbnails for the current page) goes ahead of scans and conversions. A long conversion or a Comic Vine wait must not block other jobs.
- The browser receives progress through server-sent events and falls back to polling. **(call)**

## 10. Plugins

### 10.1 How they work

- A plugin is a folder with a `plugin.json` manifest: ID, name, version, plugin API version, start command, capabilities and a settings description.
- Tankobox starts it per job and exchanges one JSON message per line over standard input and output. Standard error goes to the job log.
- Messages: start, progress, log, result, error and cancel. Plugins never wait for the user. If a choice is needed, the plugin returns a proposal and moves on; Tankobox stores it and runs the plugin again with the answer. **(call)**
- **Capabilities in version 1:** commands on selected comics, metadata search and fetch, and events (comic added, comic opened, conversion finished). Events are sent in batches, and a library's first scan sends none. Metadata proposed by an event plugin waits for review like any other. **(call)**
- Settings forms are built by Tankobox from the manifest: text, secret, number, switch and choice.
- **Plugins never change library files or the database.** They get read access to paths (a cached copy, for cloud comics) and a private work folder, then return files or proposed metadata. Tankobox validates these and applies them through section 8.
- A plugin that sends invalid messages, exits early or goes silent beyond its timeout fails its job only. Cancel asks it to stop, then kills it and its child processes after 10 seconds.
- An event plugin that fails repeatedly is disabled with a notice.

### 10.2 Installing and trust

Third-party plugins are added by copying a folder to `/config/plugins` and enabling it in the UI. The app states clearly that plugins run with the container's access and are **not sandboxed**. The "never change files" rule is a contract, not an enforced barrier. The image supports Python plugins; other languages must bring a self-contained program for the machine's processor. Bundled plugins each have their own Python environment so their dependencies don't clash.

### 10.3 Converter plugin

- Uses [KCC](https://github.com/ciromattia/kcc)'s command-line tool at a pinned version.
- The user picks comics, a device profile and a format: CBZ, EPUB, KEPUB, PDF, or MOBI/AZW3 when available. Common KCC options are exposed: manga mode, splitting, cropping, quality and size limit.
- Results go to `/output` if mounted; otherwise they are offered as downloads for 7 days. Originals are never changed. **(call)**
- **MOBI is optional.** KindleGen is not included. On Intel/AMD the user can supply it, and the UI explains how. On ARM it is unavailable.

### 10.4 Comic Vine plugin

1. The user selects comics and chooses "Get metadata".
2. Tankobox passes known metadata, or values from the filename.
3. The plugin searches Comic Vine and compares covers.
4. Results are **clear** (one strong match) or **needs review** (several, weak or none). For review, covers are shown side by side, with manual search.
5. A preview shows field changes. Nothing is saved until the user applies it, even for clear matches. Locked fields are kept unless the user ticks them.

- **Review is a saved queue.** Finished matches can be reviewed and applied while the rest of the batch runs, or days later. The queue survives restarts. **(call)**
- Choosing a series once is remembered. It is used for issues not yet processed, and waiting issues of that series are matched again.
- **Key:** each user supplies their own. It can be set in the UI or through an environment variable or Docker secret. It is never logged or sent back to the browser. ComicTagger contains a built-in default key; the plugin must not use it.
- **Limits:** at most 200 requests per resource per hour and no more than 10 in 10 seconds. **(call)** Counters survive restarts. On a block, the job waits and backs off.
- **Cache:** series and issue data are kept for 30 days, with a manual refresh. **(call)**
- Each matched comic links to its Comic Vine page.
- **Base:** adapt [ComicTagger](https://github.com/comictagger/comictagger) (Apache-2.0), which has the search, rate limiting and cover matching. If it doesn't fit, write a small client against the same plugin interface. Spike 2 (section 14) recommends the small client, so this choice is open until plan 5, when Rick decides.

The metadata interface is generic so another source, such as Metron, can be added later.

## 11. Security

- Passwords are hashed with Argon2id. Sessions use HTTP-only, same-site cookies, marked secure whenever the request came over HTTPS, including through a configured trusted proxy. State-changing requests have CSRF protection. Login attempts are limited. A command inside the container resets the password.
- HTTPS is left to a reverse proxy. Plain HTTP works for local use, with a notice.
- Every path is resolved and must stay inside its library root. Links that lead outside are refused.
- Archives are untrusted: limits on entry count, unpacked size and image dimensions; no extraction outside the work folder; XML parsed with external entities disabled.
- Descriptions from Comic Vine are HTML and are sanitized before display.
- Logs contain no secrets.
- Without HTTPS, the app refuses cloud sign-in unless it is opened at `localhost`, because a main account password would cross the network unprotected. **(call)**

## 12. Quality targets

- **Scale:** 20,000 comics. On a typical home server the grid is usable within 2 seconds, searches return within 500 ms, and a preloaded page turn appears within 200 ms. **(call)** Cloud libraries meet these once covers and the open comic are cached.
- **Accessibility:** WCAG 2.1 AA, including full keyboard use.
- **Browsers:** current Safari, Chrome, Firefox and Edge, including tablets.
- **Health:** a health endpoint covers the web process, worker and database. Logs are structured.
- **Text:** English first, with UI strings kept in one place. Default time zone comes from `TZ`.

## 13. Testing

- Test-first development, with at least 80% coverage on changed code.
- Unit tests cover templates, filename parsing, smart-list rules, field locking and matching decisions.
- Integration tests use generated sample files, including damaged, oversized and hostile archives.
- File-safety tests stop the process at each step in section 8 and confirm no comic is lost.
- One storage test suite runs against local folders and rclone with a local test server. Real cloud accounts are only used by hand.
- A contract test suite runs against any plugin. Comic Vine is always mocked in automated tests.
- End-to-end tests cover first run, scan and read, organize and undo, tag, and convert.
- CI runs tests, linting and dependency scans, and builds both processor types. Dependencies are pinned.

## 14. Order of work

**Spikes first (throwaway):**

1. A 20,000-cover grid in the browser.
2. ComicTagger's search and matching used without its desktop UI, with a real key.
3. KCC and CBR reading in one image, on both processor types.
4. rclone reading Rick's iCloud comics from inside a container, without downloading whole files.

Spikes 1, 3 and 4 passed on 2026-12-22 for what they exercised; the findings are in `docs/spikes/`. Not exercised by them:

- Spike 3: every real CBR was non-solid RAR4. Solid and RAR5 archives were read from test archives but not timed, and no comic of either kind from a real collection was tried. The small RAR4, RAR5, solid and Blake2 files in `tests/data/` have since covered reading them, not their speed.
- Spike 4: no real Google account was tried, and iCloud's two-factor step was read in rclone's source, not run. Plan 2 has to show both sign-ins work in the browser.

Spike 2 is done, with findings in `docs/spikes/comictagger.md`. It matched 12 of 12 comics correctly, all easy cases from 4 series runs. No manga was tried, so manga matching stays unproven. The spike recommends writing a small client of our own rather than adapting ComicTagger. Rick decides this when the Comic Vine plugin is planned (plan 5).

**Then, each usable on its own:**

1. Container, setup, libraries, scanning, browsing and reader.
2. Cloud connections: sign-in, scanning and reading.
3. Backup, metadata editing, safe file changes (local and cloud), repack and organizer.
4. Plugin system and converter.
5. Comic Vine plugin.
6. Smart lists and duplicate finder.

## 15. Open points and risks

- **Licence:** version 1 is planned for Rick's own use first. **(call)** The source is on GitHub, but Tankobox's own licence was undecided when this was written (see the next point). It had to be settled before the image is published, because KCC depends on PyMuPDF, whose licence terms need checking, and CBR tools can have their own terms. Private use isn't held up by this.
- **Licence, decided 2026-12-25:** Rick chose AGPL-3.0 (`AGPL-3.0-only`). It fits everything the image holds today, and PyMuPDF, which KCC needs, has the same licence.
- **iCloud** access is unofficial and Apple can break it at any time. rclone rates it among its less mature connections. If spike 4 fails, a synced local folder is the fallback for iCloud.
- **Comic Vine** can refuse access at any time. All other features must work without it.
- **Large first-time tagging will be slow.** Full credits need one request per issue, so 20,000 issues would take at least 100 hours. The UI must show an estimate.

## 16. Left to the builder

Exact libraries for the database, archives, images and PDF; the React component library and visual design; API shapes; table layout; the process supervisor; template syntax details beyond section 7.6; thumbnail sizes and format; and cover-match thresholds, tuned during spike 2.

Homelab deployment (compose file, Traefik route, landing card) is a separate piece of work in the self-hosting repository.
