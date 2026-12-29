# AGENTS.md

This file provides guidance to coding agents, such as Codex, when working with code in this repository.

## Status

Tankobox is a self-hosted web app, shipped as one Docker image, for organizing, tagging, converting and reading comics and manga. Part A was approved on 2026-12-22. Part B, the first usable version (Tasks 5 to 18), was released as 0.1.0 on 2026-12-25, and later versions follow (see `CHANGELOG.md` for what each one has). It has libraries, scanning, covers, browsing, search, the reader, the container, end-to-end tests and the documents. Rick tried 0.1.0 and approved it. `README.md` and `docs/user-guide.md` are for people running it, `ARCHITECTURE.md` and `docs/adr/` say why it is built this way. Organizing, converting, cloud storage and plugins are not built.

- **Design spec** (what and why; approved): `docs/superpowers/specs/2026-12-22-tankobox-design.md`. Items marked **(call)** were the document author's choices, not Rick's.
- **Plan of the first version** (how, task by task; done): `docs/superpowers/plans/2026-12-22-libraries-and-reader.md`. It covers the spikes and the first usable version. Cloud storage, metadata editing and file changes, plugins, Comic Vine and smart lists each get a later plan in the same folder, so don't build them early.

Each plan task lists its files, interfaces, decisions and first failing tests. Read the whole task, plus the plan's Global Constraints and Review Focus, before starting it.

## Repository

- GitHub: `rgoshen/tankobox`, **public**, under AGPL-3.0-only (Rick's choice, 2026-12-25). A new dependency must be compatible with it. Never commit keys, sign-in details, comic files, or titles and paths from Rick's own library. Spike findings report counts and sizes only.
- GitFlow: `main` is protected by a ruleset (a pull request, thirteen CI checks, the branch name and the pull request title), and `develop`, the integration branch, by two of its own (no force push or deletion; a pull request, the thirteen CI checks, the branch name and the title, which only the deploy key of releases may skip). Both allow only merge commits, which the changelog is read from. Use `feature/` for features, `bugfix/` for fixes, `docs/` for documentation and `chore/` for maintenance. Never merge `spike/` branches. Releases use `release/X.Y.Z` and urgent fixes `hotfix/X.Y.Z`. `.github/scripts/check-branch-name.sh` holds the rule. The rulesets name checks by their job name, so a renamed job means changing them.
- Dependabot's pull requests go to `develop` from `dependabot/` branches (`.github/dependabot.yml`). `.github/scripts/rate_update.py` says whether one merges by itself (one signed commit, minor or patch updates or a new digest of the same image tag, no name in its `HELD` list, no new major version in a lock file, a branch made for `develop`); `decide_release.py` says each day whether `develop` needs a release, a wait, a level or nothing. A closed release hides only the updates it had, and a pushed `hotfix/` branch goes first, so push one as soon as it is made and delete an abandoned one. The job that prepares a release installs only `git-cliff` (the `release` group of `pyproject.toml`), and both scripts run on the runner's Python 3.12 with the standard library only. A revert of an update is titled `fix:` or `chore:` by the update's title and adds an `ignore` entry to `.github/dependabot.yml`. `main` is the default branch, so a workflow that runs on a schedule or on `pull_request_target`, and Dependabot's settings, count once they are there. Security fixes open against `main`, and are moved to `develop` for a person. A private GitHub App, whose client ID and key are in the `automation` environment that only `main` can use, opens and merges the pull requests of releases and of levelling, and merges updates. An Actions policy lets `dependency-updates.yml`, and only it, run on `pull_request_target`. See "Dependency updates" in `CONTRIBUTING.md`.
- Conventional Commits, with no co-author or AI-generation lines. Prepend an entry to `SUMMARY.md` before every commit.
- `CHANGELOG.md` and the version are written by the "Prepare release" workflow, from pull request titles (`cliff.toml`): `feat`, `perf` and `fix` titles are read by people who run Tankobox, so write them for those people, and don't edit the changelog in a feature. Merging a release into `main` publishes it (`publish.yml`), and then moves `develop` to it with a deploy key (`.github/scripts/level-develop.sh`), or opens a pull request if `develop` has newer work. That key also pushes the tag, as the built-in token can't make a ref for a commit whose workflows differ from the default branch's. See "Make a release" in `CONTRIBUTING.md`.
- `CLAUDE.md` and `AGENTS.md` have the same instructions, the second for coding agents that don't read `CLAUDE.md`. Change both together (`tests/unit/test_agents_file.py` checks).
- Once Rick asks for a task, push its branch and open its small pull requests into `develop` without asking again (Rick's choice, 2026-12-29). Merging, releasing and changing GitHub settings need Rick's yes, which they can give together with the task. Ask before every force push.
- `data/` is ignored by git and private. It holds Rick's sample comics (`data/tankobox-samples`: never change them or print their names) and the script and images used to make RAR test files (`data/tankobox-rar-kit`). `tests/data/` is different: it is committed and holds only generated files.

## Order of work

- Parts A and B (Tasks 1-18) are finished. New work comes from the GitHub issues of `rgoshen/tankobox`, in the order of the "Stage" field of GitHub project 6 unless Rick picks another. Each issue gets its own branch from `develop`.
- An issue labelled "needs planning" gets a design and a plan that Rick approves before any building. An issue labelled "ready to build" needs only its entry in `TODO.md`.
- When a pull request that finishes an issue is merged into `develop`, GitHub doesn't close the issue by itself. Link it, close it, and check that it is Done on the project.
- Spikes are throwaway work on `spike/<name>` branches that are never merged. Only their findings in `docs/spikes/` are committed, to `develop`.
- The Comic Vine key is Rick's own and is read from `COMICVINE_API_KEY`. Only Rick types Apple sign-in details, into rclone; those details never go in chat, files or logs.

## Commands

```bash
# Python
uv run tankobox serve                                      # upgrade the database, run web and worker
uv run tankobox reset-password                              # new admin password; signs everyone out
uv sync --locked                                            # set up .venv
uv run pytest                                               # all tests
uv run pytest tests/unit/test_config.py -v                  # one file
uv run pytest tests/integration/test_scan_fuzz.py           # random scans; run after changing the scanner
TANKOBOX_FUZZ_TRIALS=1000 uv run pytest tests/integration/test_scan_fuzz.py  # more than the usual 30
uv run pytest tests/unit/test_config.py::test_empty_variable_keeps_the_default -v   # one test
uv run pytest --cov=tankobox --cov-fail-under=80            # as CI runs it
uv run ruff check && uv run ruff format --check
uv run mypy --strict src tests/memory_uow.py             # the fakes are checked against the ports
uv run alembic revision -m "add ..."                        # new, empty migration to fill in
uv export --locked --all-groups --no-emit-project --format requirements-txt -o /tmp/reqs.txt &&
  uv run pip-audit --require-hashes --disable-pip -r /tmp/reqs.txt \
    --ignore-vuln GHSA-rr9w-vmjp-9cg9                        # dependency audit, as CI runs it

# Web app (Node and pnpm versions are pinned in web/package.json)
pnpm --dir web install --frozen-lockfile
pnpm --dir web test --run
pnpm --dir web lint
pnpm --dir web typecheck
pnpm --dir web build                                        # to web/dist, which the server serves
pnpm --dir web gen:api                                      # after changing the API; check:api in CI
pnpm --dir web dev                                          # proxies /api to port 8080

# Container
bash tests/e2e/test_container.sh                            # builds the image and checks it, as CI does
TANKOBOX_PLATFORM=linux/amd64 bash tests/e2e/test_container.sh   # or TANKOBOX_IMAGE=... to reuse one

# End-to-end: Playwright in tests/e2e, run from web/, against the real container. Needs Docker.
pnpm --dir web exec playwright install chromium firefox webkit   # once
pnpm --dir web e2e                                          # builds the image; TANKOBOX_IMAGE=... to reuse one
pnpm --dir web e2e --grep-invert @scale                     # without the 20,000-comic timings
```

RAR tests need `unar` installed, and JPEG XL tests need `djxl` and `jxlinfo` (libjxl). Both skip locally without them but must run in CI. `tests/factories.py` makes small comics of every format, including stored RARs; the compressed, solid and Blake2 RARs in `tests/data/` were made once with `rar`, and the `.jxl` files there with `cjxl`.

Database changes go in a new migration under `migrations/versions/`, and `infrastructure/tables.py` must match it (`test_models_match_migrations` checks). The schema is only ever changed through `upgrade()`, which runs all pending migrations in one transaction. The `comic_search` and `comic_search_trigram` FTS5 tables have no model.

A comic's search rows are written in the transaction that changes its fields or path: the scanner through `search_index.write`, anything else through `catalog.reindex`. A trigger removes a comic's index rows with it. Comic and library ids are never used again (`AUTOINCREMENT`). A migration that rebuilds either table must keep that, and one that rebuilds `comic` must create the trigger again. `domain/search.py` folds both what is indexed and what is asked for; changing it needs a migration that reindexes. It also makes the stored sort keys, where the title key follows what `web/src/names.ts` shows (title, or else series and place, or else file name); changing those needs a migration that works them out again. An unchanged file's name is not read again, so a change to what `domain/filename.py` gives needs a migration that empties `comic.filename_type` for the names it may change; the next scan reads those again without opening the files.

## Architecture

One Python codebase (`src/tankobox/`) runs as two processes, started by `tankobox serve`:

- **web:** FastAPI, serving the API and the built React app from `web/dist` (`TANKOBOX_WEB_DIR`).
- **worker:** scans, thumbnails and other jobs, with one thread per lane (interactive, scan, long) so slow work never blocks what the user is looking at.

After a scan, finished jobs beyond the newest few of each library and kind are removed (`JobQueue.prune`), never one of the newest 20, which the live updates follow. One scan removes at most 1,000, with a gap between batches so that other writes get in.

`supervisor.py` restarts a process that ends (5 times in a minute, then exits with 1) and kills what is left of its process group first, so that there are never two workers.

They communicate only through one SQLite database (WAL mode) in `/config`, which also holds the job queue. There is no Redis or other service.

Layers are `domain` → `application` → `infrastructure`, with `web/` and `worker/` at the edges. `domain/` may import only the standard library and itself; `tests/unit/test_layers.py` enforces this.

`application/` depends only on interfaces it owns, in `application/ports/`, and imports nothing from `infrastructure`, no database library, no Pillow and no archive library (`docs/adr/0001-application-ports.md`). `tests/unit/test_layers.py` enforces this. `web/`, `worker/` and `cli` build the implementations and pass them in: the unit of work, drawing, the comic opener, the `ComicInfo.xml` parser and the storage of a library.

Drawing is `infrastructure/image_drawing.py`, behind `Drawing` and `CoverStore` (`application/ports/images.py`); what is drawn (limits, formats) is `domain/image_rules.py`, read as `image_rules.NAME` so that there is one value to change.

Two interfaces keep the rest of the code independent of where and how comics are stored:

- **`Storage`** (`application/ports/storage.py`): `storage_for(library, libraries_dir)` (`infrastructure/storage.py`) is the only way other code reaches library files; the edges pass it to the application as `Storages`, with the folder bound. A library's `root_path` is relative to the libraries folder (`""` is all of it). Local folders come first; rclone-backed cloud storage is added in plan 2 and must pass the same contract tests. The libraries use case asks about folders through `LibraryFolders` (`application/ports/folders.py`).
- **`open_comic`** (`infrastructure/archives/`): one `ComicReader` (`application/ports/comics.py`) for every format. Callers handle what that module names: `UnreadableComic` for a bad file, `ToolError` for a fault of ours, and `OSError`, which means the storage failed, not that the comic is damaged. Format is detected from file contents, not the extension. ZIP, 7Z and PDF readers must use only the seekable stream, so cloud files don't need a full download. A CB7 is read only if it uses COPY, LZMA, LZMA2 or BZip2 (with delta or BCJ filters), because `py7zr` cannot bound the other decoders.

## The container

`Dockerfile` builds the web app, then the Python environment, then an image with neither Node nor uv. `entrypoint.sh` starts as root only to give `/config` to `PUID:PGID` (never `/libraries` or `/output`), then becomes that user with no capabilities before starting `tini`, so nothing keeps running as root and no capability is needed to stop it. With `--user` it does neither. `.dockerignore` leaves out everything it does not name: a new file the image needs must be added there. Raise a base image's version and digest together, and pnpm's version with `web/package.json`. `compose.example.yml` runs it read-only with four capabilities, and the container test starts it as written. The version is SemVer, in `pyproject.toml`. `uv.lock`, the Dockerfile's `ARG VERSION` default and the image in `compose.example.yml` carry the same number (`tests/unit/test_version.py` and `test_compose_example.py` check), so raise all four together; the app gets it from `GET /api/about` and `web/package.json` has none.

## Rules that are easy to break

**Files and scanning**

- Losing or silently changing a user's comics is the worst possible failure. The first version never writes to a library folder, apart from a temporary `.tankobox-probe-*` file that tests write access. Later file changes all go through the single journaled service in spec section 8.
- An unreachable or unexpectedly empty library is **offline**, not deleted. Scans mark comics missing as their very last step, and ask for confirmation when more than 20% (and at least 10) vanish at once. An approval covers the comic ids that were waiting, not a number of them.
- A file that can't be read, or is damaged, may be a copy still arriving. While one is new or changed, the scan holds back anything it could be part of (a whole rename chain, or a path that now holds something else). A file that is the same as at the last finished scan (`library.unread_files`) is not waited for again.
- A once-good comic whose file is now damaged, or can't be read and is not the size and time on record, keeps everything. If another new or changed file has its pages, the comic moves there. A damaged file then gets its own record; one that can't be read gets none until it can be.
- A comic's identity across moves is its **fingerprint**: a hash of page sizes and CRCs in reading order. It must not change with filename or `ComicInfo.xml`. A new file counts as a move only if exactly one comic with its fingerprint left its path in this scan (including one waiting to be confirmed as missing), or, if none did, exactly one already missing comic has it. Two new files with the same fingerprint are never a move.
- While `library.just_moved` is set, a path's record never takes other pages, and every comic that is gone and not confirmed is asked about, however few. The exception is a record that was never read and has nothing of the user's: it still takes the content. A scan clears it once nothing waits, nothing is newly unreadable, every known comic showed in the listing, and no file it could not read still differs from the record at its path.
- While the mark is up, an approval the scan could not decide — a path it put off, or a comic it neither marked missing nor found — is kept for the next scan; settling the library clears it.
- Paths are stored twice: `relative_path` (NFC, for comparing) and `disk_path` (the exact name, for opening). macOS can return the same Japanese filename in either form.

**Page images**

- Cache pages and covers by fingerprint, never by comic id (a comic's file can be replaced). Never store or serve a page before the opened file's fingerprint has matched the database.
- Only a URL whose `v` is the current fingerprint is `immutable`. Placeholders, 202s and errors are `no-store`. Image errors carry a `code` for the web app to translate.
- Covers no comic record has (missing comics keep theirs) are removed after each scan and library removal (`application/tidying.py`). This runs only in the scan lane: a scan saves a cover before its record.
- Only the worker writes in `/config/thumbnails`. It removes half-written covers before its lanes start (`CoverFiles.tidy_at_start`), as nothing is being written then; anything else that writes there would break that. No clean-up in `/config` follows a link.
- Only the web process may own the page cache (`/config/cache/pages`). JXL pages are decoded by libjxl's `djxl` and `jxlinfo` (`infrastructure/jxl.py`), never by Pillow; without them they are placeholders. Only still images are decoded (an animated or layered one is a placeholder), and one `djxl` runs at a time in each process, as each can take over 1 GiB.

**Metadata**

- Sources rank user edit > applied plugin result > file > filename. A lower source never replaces a higher one, and a field missing from a file never clears a stored value.
- In manga libraries, volume and chapter are separate fields (`Volume` and `Number`). In comics libraries, `Number` is the issue.

**Security and licensing**

- Archives are untrusted input. Enforce limits on bytes actually read, not declared sizes, and never extract using an archive's own paths. Covers have their own, much lower pixel limit (`domain/image_rules.py`), and large ones are decoded one at a time.
- Every `/api` route requires login except those in `PUBLIC` (`web/app.py`): setup, login and health. Middleware enforces it, so new routes are protected by default; take the `Admin` dependency from `web/deps.py` for the username. State-changing requests need the `X-Tankobox: 1` header.
- A locked database is answered with 503, code `database_busy` and `Retry-After`, on any route; clients retry it. Code outside `infrastructure` gets `DatabaseBusy`, from the unit of work; any other database failure is its base, `DatabaseUnavailable`, and stays a 500, except a full database (`DatabaseFull`), which any route answers with 507, code `disk_full`. A write that can hold the lock for long, such as a scan's moves, must stay well under the 5 s busy timeout.
- Request bodies are capped at 64 KiB. A route that needs more uses `@allow_body(size)` under its route decorator, not FastAPI's `max_body_size`, which answers outside our headers and logs a traceback.
- Only `web/deps.py` reads `X-Forwarded-*`, and only from `trusted_proxies`. Uvicorn runs with `proxy_headers=False`.
- `GET /api/events` is fed by one poller for all streams (`web/events.py`). Uvicorn waits for open requests before shutting the app down, so the server subclass in `web/app.py` ends the streams when the signal arrives.
- Both processes set up logging with `configure_logging()` (`logs.py`): one JSON object per line. The setup code is the only secret ever logged.
- Don't copy code from ComicRackCE, which was decompiled from a closed-source app. Don't use ComicTagger's built-in Comic Vine key.

**Web app**

- UI text lives in `web/src/strings.ts`. API types are generated from FastAPI's schema with `openapi-typescript`, and CI fails if they are out of date.
- Call the server only through `api()` (`web/src/api.ts`): it adds the header, retries a locked database and handles sign-out.
- Show a cover only through `Cover` (`components/Cover.tsx`): asking for one can queue a job, so it waits for the cell to settle and takes its turn (`coverQueue.ts`). While a list is sorted anew its last answer stays on screen (`useLastAnswer`), for a change of order only. Long lists use `VirtualGrid`, which also owns the scroll position of a library's page (the list view passes it a `table`, whose header row is sticky and whose height the virtualiser must be told); the router's scroll restoration is off for `/libraries/`. The list's column widths and narrow row height come from measuring its widest texts in the page's own font (`components/listColumns.tsx`); don't fit them to one machine's font. The library page draws that ruler, as it also decides from it whether the boxes that sort are needed beside the headers.
- Draw a comic's name through `Name` (`components/Name.tsx`), which cuts the series and not the volume and number after it. Under a cover there is room for four lines (`CAPTION_REM`), and the rows are not measured: a new line there must take the place of another.
- jsdom has no layout: `web/src/test/layout.ts` gives the grid a width and a scroll position. Check anything about size or scrolling in a real browser too.
- Colours are tokens in `web/src/theme.css`, checked for contrast by a test. The theme follows the system, so no script runs before the page is drawn.
- The content security policy allows nothing from another host and no inline script. Fonts are bundled.
- The reader (`web/src/reader/`) fetches pages itself, at most six at a time, and shows one only once decoded. Opening a comic saves no progress; only turning a page does. Each comic has one saver that outlives the reader and retries until its newest place is saved; anything else that sets progress must take the saver's name and count (`drop()`). The reader's saves also send `v`, the fingerprint of the file the page is in, and `set_progress` stores nothing for another file (409 `file_changed`); marking as read or unread sends none.
- What a report does to progress and history is `next_progress` in `domain/browsing.py`. A save also names its `reading` (one opening of the reader, or turning on from page 1 after its end), which the history counts once; an end owed for a place already left goes as `past`, under the reader's name but with no `sequence`. A report from a web app that sends no `reading` never turns a finished comic back.
- Dependencies must be a week old (`web/pnpm-workspace.yaml`), and none may run an install script. Python ones, indirect ones too, must be a week old as well (`exclude-newer` in `pyproject.toml`); `exclude-newer-package = { NAME = false }` lets a security fix through.
