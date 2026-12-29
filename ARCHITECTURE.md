# Architecture

Tankobox is a web app for one person or household, run from one Docker image. This page says how it is put together and why. The [design spec](docs/superpowers/specs/2026-12-22-tankobox-design.md) says what it is meant to become.

## Processes

`tankobox serve` upgrades the database and then supervises two processes:

- **web** answers the browser: the API and the built React app.
- **worker** does the slow things: scans and covers. It has separate lanes, so a long scan does not hold up what someone is looking at.

They share nothing but the SQLite database and files in `/config`. Either can end and be started again without the other. The cost is that they can only coordinate through the database, so writes are kept short.

Python was chosen for both, with a React front end ([ADR 0002](docs/adr/0002-python-web-app.md)). The job queue is a table in the same database, so there is no second service to run ([ADR 0003](docs/adr/0003-sqlite-job-queue.md)).

## Layers

The `domain` holds the rules (file names, page order, which metadata wins, what a scan may mark as missing) and uses only the standard library. The `application` holds the use cases and reaches the database, the files and the image libraries through interfaces it defines itself ([ADR 0001](docs/adr/0001-application-ports.md)). `infrastructure` implements them. The web app and the worker are the edges that put the two together.

This costs some mapping code between stored rows and what the use cases see. It buys use cases that are tested without SQLite, and room for cloud storage behind the same `Storage` interface. A test fails if a layer imports what it should not.

## Scanning, and not losing things

The worst thing a library manager can do is damage a collection or forget it. So:

- This version does not write to library folders, apart from a small temporary file that tests whether it could.
- A library that cannot be read, or is suddenly empty, is **offline**. Nothing is removed.
- Marking comics as missing is the last step of a scan, in one transaction. If many vanish at once, it waits to be told.
- A damaged or unreadable file may still be copying, so it does not replace what was known.
- A comic that is marked missing keeps its details and reading progress, and gets them back if the file returns.

The price is that the database can lag behind the folders until a later scan, or until someone confirms.

## Following moved files

A comic is recognised by a **fingerprint** of the sizes and checksums of its pages in reading order, not by its name. A renamed or moved file therefore keeps its progress, and editing `ComicInfo.xml` does not change what comic it is. When two files could be the same moved comic, neither is assumed to be: a wrong match would give one comic another's history, which is worse than a new entry. A file whose pages changed but whose path did not is still the same comic — unless the library is marked as just moved: then a path's record never takes other pages, the pages that arrived get a record of their own, and the record that was there keeps its pages and progress until its file is confirmed gone or found again under its new name. One that was moved and changed at once is taken for a new one.

## Reading progress and history

One row says where a comic has got to, and a row for each time it was finished is its history. The reader names each reading, one opening of a comic, or going on from its first page again after its end, and a reading is counted once, however often and in whatever order its saves arrive. Within the reading that finished it a comic stays read, so looking back is not reading it again; a new reading that turns a page puts it in progress. A save that arrives after a later one moves nothing. Nor does one whose place is older than what has been stored since by anyone else, a mark included, such as a retry after the network was down: each save says how long ago its place was reached, so no clocks have to agree, and a record dated after the server's own time, from a clock since set back, holds nothing off. What such a report stores, and the read it adds, are dated when the place was reached and not when the report arrived, so that a late retry does not pass for newer than a place reached after it. The browser's word dates nothing more than 30 days back, and a record's date never goes back. So "last read", the list sorted by it, the time the status changed and the history give the time of reading; a mark, an end sent apart for the history and a web app that sends no age are dated as they arrive. An end that the reader could not save before something newer took its place is sent for the history alone. Progress and history are written in one transaction.

A comic marked unread while a reader is open on it becomes read again if the end is reached once more, without another read: the age of that place says that it is newer than the mark. From a web app that sends no age, only the reader heard from last can do that, as any other report may be an old one said again.

An end held for a file that has been replaced since is not recorded. An unsent end is sent as the tab closes, so what is lost is one that could not reach the server before then.

## Pages and covers

Covers are made during and after a scan, and pages when the reader asks. Both are cached by fingerprint, never by database id, and nothing is stored before the opened file has been checked against the fingerprint on record. Only an address that names the fingerprint may be cached by the browser for good. The page cache has a size limit. Covers have none, but those no comic record has are removed after each scan and library removal, in the scan lane, so that it can't run while a scan is adding one. Half-written covers are removed when the worker starts, before anything draws one.

Each archive format is read through one interface, with the format detected from the file's contents. ZIP, 7z and PDF are read by seeking, not by unpacking the whole file, which cloud storage will need.

## Jobs

A job is a row. A worker claims it, reports progress and a heartbeat, and records failures item by item. A job whose worker stops is picked up again, so every job must be safe to run twice. The web app learns of changes by polling the database once and sending events to every open browser.

## Security

- Comic files are untrusted input. Limits apply to the bytes actually read, not to what an archive claims, and nothing is unpacked to a path the archive chooses.
- There is one account. A setup code from the log protects a new install; passwords are hashed with Argon2; repeated failures are limited by address.
- Every API route needs a session except setup, sign-in and health, enforced in one place so that a new route is protected by default.
- Forwarded headers are believed only from proxies named in the settings.
- The browser is told to load nothing from other hosts and to run no inline script.
- The container runs as an ordinary user with no capabilities. The example runs it with a read-only file system.

TLS is not the app's job: a reverse proxy does it.

## Known trade-offs

- **SQLite** means one machine and a local disk. It does not work safely from a network share.
- **Scheduled scans, not file watching.** Watching does not work on network drives and cloud folders, so there is one way that does, at the cost of delay.
- **One `djxl` at a time per process**, because decoding a large JPEG XL page can take over a gigabyte. Pages can wait their turn.
- **Large 7z and RAR files** are slower to open at a given page than ZIP, especially when "solid".
- The web app assumes it is served at the root of its address.
