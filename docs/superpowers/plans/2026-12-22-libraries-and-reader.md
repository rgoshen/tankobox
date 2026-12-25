# Libraries and Reader Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Prove the three risky parts of Tankobox, then ship its first usable version: a Docker web app that scans comic and manga libraries, lets you browse and search them, and reads them.

**Architecture:** One Python codebase runs as two processes, web and worker, sharing a SQLite database that also holds the job queue. Domain rules are plain Python with no framework imports; application services use them; infrastructure handles SQLite, archives and disk. A React app is built to static files and served by FastAPI.

**Tech Stack:** Python 3.14, uv, FastAPI, SQLAlchemy 2.1, Alembic, Pillow, rarfile + `unar`, py7zr, pypdfium2, React 19, TypeScript, Vite, TanStack Query/Router/Virtual, pytest, Vitest, Playwright, Docker.

**Spec:** `docs/superpowers/specs/2026-12-22-tankobox-design.md`

## Scope

This plan covers the spikes and step 1 of spec section 14. The other five steps each get their own plan once this one is done, because the spikes decide details in them:

| Plan | Covers |
|---|---|
| **This one** | Spikes; container, setup, libraries, scanning, browsing, search, reader |
| 2 | Cloud connections: in-app sign-in, scanning and reading (iCloud Drive, Google Drive) |
| 3 | Backup, metadata editing, safe file changes, repack, organizer, undo |
| 4 | Plugin system and converter |
| 5 | Comic Vine plugin and review queue |
| 6 | Smart lists and duplicate finder |

**This version never writes to a library folder**, apart from one temporary probe file when testing write access.

## Global Constraints

- Python `>=3.14,<3.15`. Container base `python:3.14-slim-trixie`, built for `linux/amd64` and `linux/arm64`.
- Dependencies are pinned by `uv.lock` and `pnpm-lock.yaml`. Both are committed.
- `src/tankobox/domain/` imports only the standard library and itself.
- Container paths: `/config`, `/libraries`, `/output`. Runs as `PUID`:`PGID`, never as root.
- Formats: CBZ/ZIP, CBR/RAR, CB7/7Z, PDF, image folders.
- Offline rule: more than 20% of a library's comics, and at least 10, vanishing in one scan needs confirmation.
- Metadata source rank: user edit, applied plugin result, file, filename. A lower source never replaces a higher one.
- Targets at 20,000 comics: grid usable within 2 s, search within 500 ms, preloaded page turn within 200 ms.
- WCAG 2.1 AA. UI strings live in `web/src/strings.ts`.
- Logs contain no secrets.
- No code is copied from ComicRackCE.
- Test first; at least 80% coverage on changed code.
- GitFlow: `main`, `develop`, and work on `feature/libraries-and-reader`. Conventional Commits. No co-author or AI-generation lines. Push only with Rick's go-ahead. Prepend an entry to `SUMMARY.md` before every commit.

## Review Focus

1. **macOS and Japanese filenames.** The same name can arrive as NFC or NFD. A person expects one comic, not a "missing" one plus a new one. Pinned in Task 11.
2. **A file still being copied during a scan.** It should show as unreadable, then fix itself on the next scan. Pinned in Task 11. One exception: a RAR cut exactly between files shows as a shorter comic when every file left needs less than RAR 2.9 (RAR 1.5 and 2.x, and some uncompressed files from newer tools), as such an archive need not have an end marker (`docs/spikes/kcc-and-cbr.md`). A scan after the copy has finished reads it whole.
3. **A share dropping out halfway through a scan.** Nothing should be marked missing. Pinned in Task 11.
4. **RAR5 files with no stored CRC, and solid RARs.** They should still get a fingerprint and open at normal speed. Pinned in Task 7.
5. **One broken image inside a good comic.** The reader should show a placeholder for that page and carry on. Pinned in Task 12.

## File Structure

```text
pyproject.toml  uv.lock  Dockerfile  compose.example.yml  entrypoint.sh
README.md  CONTRIBUTING.md  ARCHITECTURE.md  SUMMARY.md  TODO.md
.github/workflows/ci.yml
migrations/                      Alembic
src/tankobox/
  config.py                      settings from environment
  cli.py                         serve | web | worker | reset-password
  supervisor.py                  keeps web and worker running
  domain/
    comic.py                     enums and dataclasses
    filename.py                  filename -> metadata
    merge.py                     source ranking
    pages.py                     page filtering, natural order
    scan_plan.py                 what a scan should change
  application/
    libraries.py  scanning.py  images.py  jobs.py  auth.py  catalog.py
  infrastructure/
    db.py  tables.py  safe_path.py  storage.py  comicinfo.py
    archives/__init__.py  zip.py  rar.py  sevenzip.py  pdf.py  folder.py
  web/
    app.py  deps.py  routes/{setup,auth,libraries,comics,images,jobs,health}.py
  worker/
    main.py                      lanes, lease, handlers
tests/{unit,integration,e2e}/  tests/factories.py
web/src/
  api.ts  strings.ts  routes/{setup,login,library,comic,reader}.tsx
  components/{CoverGrid,ComicList,FolderPicker,JobStatus}.tsx
  reader/{spreads,usePreload,useReaderKeys}.ts
docs/spikes/                     what each spike taught us
```

---

# Part A: Spikes

Spikes are throwaway. They live on `spike/<name>` branches that are never merged. Only the findings document is kept. No tests are needed. The repository is public, so findings give counts, sizes and timings, never titles or paths from Rick's library.

### Task 1: Repository and cover-grid spike

**Files:**
- Existing: `README.md`, `CLAUDE.md` (commit as they are)
- Modify: `.gitignore`
- Create: `SUMMARY.md`, `TODO.md`, `docs/spikes/cover-grid.md`

- [ ] **Step 1: Set up the repository**

The repository already exists, with `main` on GitHub at `rgoshen/tankobox` (public). Create `develop` from `main`. On `develop`, make sure `.gitignore` covers `.venv`, `node_modules`, `dist`, `.env`, `.DS_Store`, `.serena`, `.remember`, `/config` and `/spikes/data`, and that it does **not** ignore `web/src/lib/`. Commit the remaining project files as `docs: add project guidance and tracking files`. Then create `spike/cover-grid` from `develop`.

- [ ] **Step 2: Build the test page**

A Vite React page showing 20,000 generated 300x450 WebP covers, served by a small local server. Use `useVirtualizer` from `@tanstack/react-virtual`, virtualizing **rows**, with the column count worked out from the container width.

- [ ] **Step 3: Measure in Safari and Chrome**

Record: time until covers are visible, dropped frames during a 10-second fast scroll, position kept after resizing, and keyboard focus surviving scrolling.

- [ ] **Step 4: Write `docs/spikes/cover-grid.md` and commit it to `develop`**

It states pass or fail against "usable within 2 seconds", and the row overscan and thumbnail size to use. Commit: `docs(spike): record cover grid results`.

### Task 2: ComicTagger spike

**Needs Rick's own Comic Vine key** in the environment variable `COMICVINE_API_KEY`. This task blocks plan 5 only, so skip ahead if the key isn't ready.

**Files:**
- Create: `docs/spikes/comictagger.md`

- [ ] **Step 1: Call ComicTagger as a library**

On `spike/comictagger`, install a pinned ComicTagger without its `gui` extra. Drive `ComicVineTalker` and `IssueIdentifier` from a script. Compare the 1.5.5 release with the newest 1.6 beta, since their interfaces may differ.

- [ ] **Step 2: Match 30 real comics**

Rick picks 30 comics. No manga samples are available, so manga matching stays unproven and is a known gap for plan 5. Hide any embedded `ComicInfo.xml` from the matcher, or the test proves nothing; if it holds Comic Vine IDs, use them to check the answers. Record correct, wrong and unsure for each, the match scores, and the number of requests used.

- [ ] **Step 3: Write `docs/spikes/comictagger.md` and commit it to `develop`**

It answers: does it run without Qt; can it be prevented from using its built-in default key; are its limits 200 per hour and 10 per 10 seconds with a personal key; which score separates "clear" from "needs review"; adapt it or write our own. Commit: `docs(spike): record ComicTagger results`.

### Task 3: KCC and CBR container spike

**Files:**
- Create: `docs/spikes/kcc-and-cbr.md`

- [ ] **Step 1: Build a test image for both processor types**

On `spike/kcc-and-cbr`: `python:3.14-slim-trixie` with `unar`, `7zip` and KCC v13.0.4 in its own environment using its `requirements-docker.txt`.

- [ ] **Step 2: Try real files on both**

Read RAR4, RAR5 and solid CBRs through `rarfile` with `unar`. Convert one comic to CBZ, EPUB, KEPUB and PDF with `kcc-c2e`. Time both.

- [ ] **Step 3: Write `docs/spikes/kcc-and-cbr.md` and commit it to `develop`**

It records what worked per processor, image size, timings, and the licences of `unar`, `7zip` and `pymupdf-lite`. If `unar` fails on common files, it names the replacement for Task 7. Commit: `docs(spike): record KCC and CBR results`.

### Task 4: Cloud reading spike

**Only Rick signs in.** Rick types the Apple password and two-factor code straight into rclone in a separate terminal. They never go in chat, a file in the repository, or a log.

**Files:**
- Create: `docs/spikes/cloud-reading.md`

- [ ] **Step 1: Start rclone in a container**

On `spike/cloud-reading`, run rclone v1.76.1 as `rclone rcd --rc-serve` with a password, bound to the container's own network. Its settings live in a Docker volume that is deleted afterwards. Rick runs `rclone config` in it to add iCloud Drive.

- [ ] **Step 2: Read without changing anything**

List `eComics` and time it for about 6,400 files. For 50 CBZ files, open them through Python's `zipfile` over HTTP range requests, and read the index, `ComicInfo.xml` and first page. Record bytes downloaded against file size, time per comic and any errors or slow-downs. Download one whole comic and time it.

- [ ] **Step 3: Check that sign-in can happen in a web page**

Drive `config/create` with `nonInteractive` and `continue` using made-up iCloud details, and record the questions it returns. For Google Drive, find which sign-in return address works from a container.

- [ ] **Step 4: Write `docs/spikes/cloud-reading.md` and commit it to `develop`**

It answers: are range requests honoured; estimated first-scan time and download size for the whole library; does the sign-in survive a container restart; can both sign-ins be done in the browser. Remove the volume. Commit: `docs(spike): record cloud reading results`.

**Checkpoint:** show Rick the findings before starting Part B. If the grid or CBR spike failed, revise this plan first. If cloud reading failed, agree the fallback before plan 2.

---

# Part B: First usable version

All work is on `feature/libraries-and-reader`, from `develop`.

### Task 5: Project skeleton, settings and database

**Files:**
- Create: `pyproject.toml`, `src/tankobox/config.py`, `src/tankobox/cli.py`, `src/tankobox/infrastructure/{db,tables}.py`, `src/tankobox/domain/comic.py`, `migrations/`, `.github/workflows/ci.yml`
- Test: `tests/unit/test_config.py`, `tests/integration/test_db.py`

**Interfaces:**
- Produces:
  - `Settings(config_dir: Path, libraries_dir: Path, output_dir: Path, port: int, scan_interval_minutes: int, trusted_proxies: list[str])`, read from `TANKOBOX_*` variables. Defaults: `/config`, `/libraries`, `/output`, `8080`, `60`, `[]`.
  - `make_engine(path: Path) -> Engine`, `session_factory(engine) -> sessionmaker[Session]`, `upgrade(engine) -> None`
  - Enums: `LibraryType{COMICS, MANGA}`, `LibraryStatus{ONLINE, OFFLINE}`, `FileStatus{PRESENT, MISSING, UNREADABLE}`, `ComicFormat{CBZ, CBR, CB7, PDF, FOLDER}`, `Source{FILENAME=1, FILE=2, PLUGIN=3, USER=4}`
  - `library` has `location` (`local` for now) and a nullable `connection_id`, so plan 2 can add cloud libraries without moving data
  - Tables: `library`, `comic`, `comic_field`, `reading_progress`, `job`, `job_item`, `admin`, `session`, `setting`, and the FTS5 table `comic_search`

**Schema decisions:**
- `comic` is unique on `(library_id, relative_path)`. Its columns are `relative_path` (NFC form), `disk_path` (exact name on disk), `format`, `size`, `mtime_ns`, `page_count`, `fingerprint` (indexed), `file_status`, `status_reason`, `added_at`, and sort columns `series_sort`, `volume_sort`, `number_sort`.
- `fingerprint` and `page_count` may be empty, because a cloud comic can be listed before it has been read (plan 2).
- `comic_field` has one row per `(comic_id, name)`: `value`, `source`, `locked`.
- Times are stored in UTC.

- [ ] **Step 1: Write the failing tests**

```python
def test_defaults_match_container_paths(monkeypatch):
    s = Settings()
    assert (s.config_dir, s.libraries_dir, s.port) == (Path("/config"), Path("/libraries"), 8080)

def test_connections_use_wal_and_foreign_keys(engine):
    with engine.connect() as c:
        assert c.exec_driver_sql("PRAGMA journal_mode").scalar() == "wal"
        assert c.exec_driver_sql("PRAGMA foreign_keys").scalar() == 1
        assert c.exec_driver_sql("PRAGMA busy_timeout").scalar() == 5000

def test_same_path_twice_in_a_library_is_rejected(session, library):
    session.add_all([comic_row(library, "a.cbz"), comic_row(library, "a.cbz")])
    with pytest.raises(IntegrityError):
        session.flush()

def test_models_match_migrations(engine):
    upgrade(engine)
    assert compare_metadata(MigrationContext.configure(engine.connect()), Base.metadata) == []
```

- [ ] **Step 2: Run them.** `uv run pytest tests/unit/test_config.py tests/integration/test_db.py -v`. Expected: FAIL, modules not found.
- [ ] **Step 3: Implement.** Set the pragmas in a `connect` event listener. Exclude the FTS tables from the migration comparison.
- [ ] **Step 4: Add CI.** Separate parallel jobs: `ruff check`, `ruff format --check`, `mypy --strict src`, `pytest --cov=tankobox --cov-fail-under=80`, and `pip-audit`. A test in `tests/unit/test_layers.py` fails if a file in `domain/` imports anything outside the standard library or `tankobox.domain`.
- [ ] **Step 5: Run everything.** Expected: all pass.
- [ ] **Step 6: Commit.** `feat(core): add settings, database schema and CI`

### Task 6: Filenames, page order and metadata ranking

**Files:**
- Create: `src/tankobox/domain/{filename,pages,merge}.py`
- Test: `tests/unit/test_filename.py`, `tests/unit/test_pages.py`, `tests/unit/test_merge.py`

**Interfaces:**
- Consumes: `LibraryType`, `Source`
- Produces:
  - `parse_filename(relative_path: str, library_type: LibraryType) -> dict[str, str]` with keys from `Series`, `Volume`, `Number`, `Year`, `Title`; absent keys are left out
  - `page_entries(names: Iterable[str]) -> list[str]`: images only, in reading order
  - `number_sort_key(number: str | None) -> float`; missing sorts last
  - `FieldValue(value: str, source: Source, locked: bool = False)`
  - `merge_scan(stored: dict[str, FieldValue], file: dict[str, str], filename: dict[str, str]) -> MergeResult(fields: dict[str, FieldValue], conflicts: set[str])`

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("path, kind, expected", [
    ("Saga 001 (2012).cbz", COMICS, {"Series": "Saga", "Number": "1", "Year": "2012"}),
    ("Batman #1.5 (2016) (Digital).cbr", COMICS, {"Series": "Batman", "Number": "1.5", "Year": "2016"}),
    ("Amazing Spider-Man 10AU.cbz", COMICS, {"Series": "Amazing Spider-Man", "Number": "10AU"}),
    ("X-Men 2099 003.cbz", COMICS, {"Series": "X-Men 2099", "Number": "3"}),
    ("Saga (2012)/003.cbz", COMICS, {"Series": "Saga", "Number": "3", "Year": "2012"}),
    ("One Piece v03.cbz", MANGA, {"Series": "One Piece", "Volume": "3"}),
    ("One Piece v03 c021.cbz", MANGA, {"Series": "One Piece", "Volume": "3", "Number": "21"}),
    ("Berserk Chapter 364.cbz", MANGA, {"Series": "Berserk", "Number": "364"}),
    ("進撃の巨人 第01巻.cbz", MANGA, {"Series": "進撃の巨人", "Volume": "1"}),
    ("Watchmen.pdf", COMICS, {"Series": "Watchmen"}),
])
def test_parse_filename(path, kind, expected):
    assert parse_filename(path, kind) == expected

def test_pages_are_natural_order_without_junk():
    names = ["p10.jpg", "p2.jpg", "__MACOSX/._p2.jpg", ".DS_Store", "ComicInfo.xml", "p1.PNG", "Thumbs.db"]
    assert page_entries(names) == ["p1.PNG", "p2.jpg", "p10.jpg"]

def test_half_issue_sorts_between_whole_ones():
    assert number_sort_key("0") < number_sort_key("½") < number_sort_key("1") < number_sort_key("1.5")

def test_scan_keeps_user_and_plugin_values_and_flags_the_conflict():
    stored = {"Series": FieldValue("Saga", USER, locked=True), "Writer": FieldValue("BKV", PLUGIN)}
    r = merge_scan(stored, file={"Series": "SAGA!", "Writer": "BKV"}, filename={})
    assert r.fields == stored and r.conflicts == {"Series"}

def test_field_missing_from_file_does_not_clear_stored_value():
    stored = {"Publisher": FieldValue("Image", FILE)}
    assert merge_scan(stored, file={}, filename={}).fields == stored

def test_file_value_replaces_filename_value():
    r = merge_scan({"Series": FieldValue("saga", FILENAME)}, file={"Series": "Saga"}, filename={"Series": "saga"})
    assert r.fields["Series"] == FieldValue("Saga", FILE)
```

Add a Hypothesis test: `parse_filename` never raises and always returns a non-empty `Series` for any non-empty filename stem.

- [ ] **Step 2: Run them.** `uv run pytest tests/unit -v`. Expected: FAIL, modules not found.
- [ ] **Step 3: Implement.** Image types are jpg, jpeg, png, webp, gif, avif, jxl and bmp. A bare trailing number counts as the issue only when something precedes it. A filename holding only a number takes its series from the parent folder.
- [ ] **Step 4: Run them.** Expected: PASS.
- [ ] **Step 5: Commit.** `feat(domain): parse filenames, order pages and rank metadata`

### Task 7: Reading comic files

**Files:**
- Create: `src/tankobox/infrastructure/archives/*.py`, `src/tankobox/infrastructure/comicinfo.py`, `tests/factories.py`
- Test: `tests/integration/test_archives.py`, `tests/unit/test_comicinfo.py`

**Interfaces:**
- Consumes: `page_entries`, `ComicFormat`
- Produces:
  - `ComicSource(name: str, open: Callable[[], BinaryIO], local_path: Path | None)`; `open` returns a seekable stream
  - `open_comic(source: Path | ComicSource) -> ComicReader`, a context manager; a `Path` is shorthand for a local source
  - `ComicReader`: `.format: ComicFormat`, `.pages: list[str]`, `.read_page(index: int) -> bytes`, `.read_pages() -> Iterator[tuple[int, bytes | None]]`, `.comicinfo() -> bytes | None`, `.fingerprint() -> str`
  - `read_pages` unpacks the comic once and gives every page with its index in `.pages`, in whatever order the archive stores them. A page that can't be read gives `None`; the rest still arrive.
  - `UnreadableComic(reason: str)`, the only exception callers need to handle
  - `Limits(max_entries=10_000, max_unpacked_bytes=8 GiB, max_page_bytes=256 MiB, max_pixels=200_000_000)`
  - `parse_comicinfo(xml: bytes) -> dict[str, str]`
  - Factories: `make_cbz(path, pages=3, comicinfo=None)`, `make_cb7`, `make_pdf`, `make_folder`, `make_rar4`, `make_rar5`

**Decisions:**
- ZIP, 7Z and PDF readers use only the seekable stream, so cloud files won't need a full download. RAR and image folders need `local_path`, because `unar` reads real files.
- Format is detected from the file's first bytes, not its extension, because CBR files are often really ZIPs. When `local_path` is `None` (a cloud file), try the ZIP index first, which can save a request of about 2 seconds. Accept it as a ZIP only if the lowest entry `header_offset` is 0; otherwise read the first bytes. Python's `zipfile` accepts data in front of a ZIP, so a RAR or PDF with a ZIP near its end would open as one.
- The fingerprint is SHA-256 over each page's `size:crc32` in reading order, prefixed `v1:`. If an archive stores no CRC, or a RAR5 entry is a reference to a repeated file (its index gives no CRC or 0), it is computed from the page's bytes. PDFs and folders hash their contents.
- PDFium is not thread-safe, so all calls go through one process-wide lock. PDF pages are rendered to JPEG at 200 dpi.
- RAR reading follows `docs/spikes/kcc-and-cbr.md`. Force `rarfile` to use only `unar`. A half-copied CBR usually opens as a shorter comic with no error, so: open with `errors="strict"`; call `needs_password()` first and refuse if true; then refuse if the archive has no entries, if any entry's data runs past the end of the file, or if any entry needs RAR 2.9 or later and there is no end-of-archive marker. This relies on undocumented `rarfile` fields, so `rarfile` is pinned and the rule is tested.
- `read_pages` for RAR streams `unar -q -o - -- <file>` and splits it using the sizes in the index, skipping RAR5 references and reusing their target's bytes. Read it in pieces, enforcing `Limits` on bytes received. Check each page by CRC, or Blake2 where there is no CRC. If a check fails, read page by page. CB7 files can be solid too, so 7Z also unpacks once. ZIP, PDF and folders read each page in turn.
- RAR test files come from two places. Factories write *stored* (uncompressed) RAR4 and RAR5 files in plain Python: `make_rar4`, `make_rar5`. Compressed, solid and Blake2 (no CRC) files need the `rar` program, so Rick makes them once from our own test images and they are committed in `tests/data/`. Until they arrive, those tests skip with a clear message; the task isn't complete without them.

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("make", [make_cbz, make_cb7, make_pdf, make_folder, make_rar4, make_rar5])
def test_reads_pages_in_order(make, tmp_path):
    with open_comic(make(tmp_path / "x", pages=12)) as c:
        assert len(c.pages) == 12
        assert Image.open(BytesIO(c.read_page(11))).size == (300, 450)

@pytest.mark.parametrize("name", ["rar4.cbr", "rar5.cbr", "solid.cbr", "blake2.cbr"])
def test_every_rar_kind_has_the_same_fingerprint_as_its_cbz(name, tmp_path):
    with open_comic(DATA / name) as rar, open_comic(DATA / "same-pages.cbz") as cbz:
        assert rar.fingerprint() == cbz.fingerprint()
        assert rar.read_page(2) == cbz.read_page(2)

@pytest.mark.parametrize("make", [make_rar4, make_rar5])
def test_cut_rar_is_unreadable(make, tmp_path): ...               # cut in a file, between entries, and before the first entry

def test_encrypted_rar_is_unreadable(tmp_path): ...               # needs_password() true, even with no entries listed

@pytest.mark.parametrize("make", [make_cbz, make_cb7, make_pdf, make_folder, make_rar4, make_rar5])
def test_read_pages_matches_read_page(make, tmp_path): ...        # every index once, same bytes

def test_read_pages_unpacks_a_solid_archive_once(spy_extract): ... # solid.cbr and a solid CB7

def test_one_bad_page_does_not_stop_the_others(tmp_path): ...     # None for that index, the rest intact

def test_cloud_file_is_a_zip_only_when_it_starts_as_one(tmp_path): ... # RAR or PDF bytes, then a ZIP: not CBZ

def test_fingerprint_ignores_name_and_metadata(tmp_path):
    a, b = make_cbz(tmp_path / "a.cbz"), make_cbz(tmp_path / "b.cbz", comicinfo="<ComicInfo/>")
    assert fingerprint(a) == fingerprint(b)

def test_cbz_index_and_cover_read_a_small_part_of_the_file(tmp_path):
    source = counting_source(make_cbz(tmp_path / "big.cbz", pages=200))   # incompressible pages
    with open_comic(source) as c:
        c.fingerprint(); c.read_page(0)
    assert source.bytes_read < source.size * 0.05

def test_zip_named_cbr_opens(tmp_path):
    with open_comic(make_cbz(tmp_path / "x.cbr")) as c:
        assert c.format is ComicFormat.CBZ

@pytest.mark.parametrize("bad", [truncated_zip, empty_file, text_file, zip_without_images, encrypted_zip, too_many_entries, zip_bomb])
def test_bad_files_are_unreadable_with_a_reason(bad, tmp_path):
    with pytest.raises(UnreadableComic) as e:
        with open_comic(bad(tmp_path)) as c:
            c.fingerprint()
    assert e.value.reason

def test_comicinfo_refuses_external_entities():
    with pytest.raises(UnreadableComic):
        parse_comicinfo(XXE_SAMPLE)
```

Also assert that `parse_comicinfo` reads `Series`, `Number`, `Volume`, `Writer`, `Manga` and `PageCount`, and ignores unknown elements.

- [ ] **Step 2: Run them.** `uv run pytest tests/integration/test_archives.py tests/unit/test_comicinfo.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement one reader per file.** Enforce limits against bytes actually read, not only declared sizes. Pages are read into memory; nothing is extracted using an archive's own paths. A bad `ComicInfo.xml` is logged and treated as absent by the scanner; it doesn't make the comic unreadable.
- [ ] **Step 4: Run them.** Expected: PASS. RAR tests skip with a clear message when `unar` is missing locally, and must run in CI.
- [ ] **Step 5: Commit.** `feat(archives): read all supported comic formats`

### Task 8: Job queue and worker

**Files:**
- Create: `src/tankobox/application/jobs.py`, `src/tankobox/worker/main.py`
- Test: `tests/integration/test_jobs.py`

**Interfaces:**
- Produces:
  - `JobState{QUEUED, RUNNING, WAITING, DONE, DONE_WITH_ERRORS, FAILED, CANCELLED}`, `Lane{INTERACTIVE, SCAN, LONG}`
  - `JobQueue.enqueue(kind: str, payload: dict, lane: Lane, dedupe_key: str | None = None) -> int`
  - `JobQueue.claim(lane: Lane, worker_id: str) -> Job | None`, `.heartbeat(job: Job)`, `.finish(job: Job)`, `.cancel(job_id)`, `.retry_failed(job_id)`, `.recover_stale(older_than: timedelta) -> int`. What the worker does to a job it holds takes the `Job` that `claim` returned, not an id: its `worker_id` and `attempts` show that the claim is still the latest
  - `JobContext.progress(done: int, total: int, message: str = "")`, `.item_failed(item: str, reason: str)`, `.raise_if_cancelled()`
  - `Worker(queue, handlers: dict[str, Callable[[JobContext, dict], None]])`
  - `worker_is_alive(session, max_age=timedelta(seconds=60)) -> bool`, from a heartbeat the worker stores in `setting`; Task 9's health check uses it

- [ ] **Step 1: Write the failing tests**

```python
def test_two_workers_never_claim_the_same_job(queue): ...        # 50 jobs, 4 threads, 50 distinct claims
def test_same_dedupe_key_returns_the_waiting_job(queue): ...     # second enqueue returns the first id
def test_long_job_does_not_block_interactive_lane(worker): ...   # thumbnail finishes while a LONG job sleeps
def test_failed_item_gives_done_with_errors(worker): ...         # state DONE_WITH_ERRORS, item reason kept
def test_cancel_stops_between_items(worker): ...                 # CANCELLED, items after the cancel not run
def test_stale_running_job_is_requeued(queue): ...               # heartbeat older than 60 s returns to QUEUED
def test_job_that_kills_the_worker_three_times_fails(queue): ... # third recovery sets FAILED, not QUEUED
```

- [ ] **Step 2: Run them.** `uv run pytest tests/integration/test_jobs.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** Claim with one `UPDATE ... WHERE id = (SELECT ...) RETURNING` inside `BEGIN IMMEDIATE`. One thread per lane, polling every 500 ms. Heartbeat every 10 seconds. A handler may read several files at once with its own small thread pool, but only the handler's own thread writes to the database. Four at a time was 3.9 times faster from iCloud.
- [ ] **Step 4: Run them.** Expected: PASS.
- [ ] **Step 5: Commit.** `feat(jobs): add persistent job queue and worker`

### Task 9: Setup and login

**Files:**
- Create: `src/tankobox/application/auth.py`, `src/tankobox/web/{app,deps}.py`, `src/tankobox/web/routes/{setup,auth,health}.py`
- Test: `tests/integration/test_auth_api.py`

**Interfaces:**
- Produces:
  - `create_app(settings: Settings) -> FastAPI`; the `require_admin` dependency, used by every route except setup, login and health
  - `GET /api/setup` -> `{needed: bool}`; `POST /api/setup {code, username, password}`
  - `POST /api/login`, `POST /api/logout`, `GET /api/me`, `GET /api/health`
  - `tankobox reset-password`, which reads the new password from the terminal and ends all sessions

**Decisions:**
- The setup code is 8 characters, printed to the log at each start until setup is done. Only its hash is stored.
- Passwords need at least 12 characters.
- Sessions last 30 days, renewed on use. Only a hash of the session token is stored.
- State-changing requests must carry the header `X-Tankobox: 1` and, when an `Origin` header is present, it must match the host.
- Five failed logins from one address in 15 minutes block it for 15 minutes. Forwarded addresses count only from `trusted_proxies`.

- [ ] **Step 1: Write the failing tests**

```python
def test_setup_needs_the_right_code(client, setup_code): ...      # wrong -> 403; right -> 201 and signed in
def test_setup_works_only_once(client, admin): ...                # 409
def test_every_other_route_needs_login(client, app): ...          # walks app.routes; all /api routes give 401
def test_change_without_header_is_refused(admin_client): ...      # 403
def test_cookie_is_secure_only_over_https(client): ...            # http: no Secure; https via trusted proxy: Secure
def test_untrusted_proxy_header_is_ignored(client): ...           # X-Forwarded-Proto from elsewhere: no Secure
def test_sixth_login_attempt_is_blocked(client, admin): ...       # 429 with Retry-After
def test_health_reports_a_stopped_worker(client): ...             # 503 when the worker heartbeat is over 60 s old
def test_logs_never_contain_the_password(client, caplog): ...
```

- [ ] **Step 2: Run them.** `uv run pytest tests/integration/test_auth_api.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** with `argon2-cffi`. The cookie is HTTP-only and `SameSite=Lax`.
- [ ] **Step 4: Run them.** Expected: PASS.
- [ ] **Step 5: Commit.** `feat(auth): add first-run setup and login`

### Task 10: Libraries and folder picker

**Files:**
- Create: `src/tankobox/infrastructure/{safe_path,storage}.py`, `src/tankobox/application/libraries.py`, `src/tankobox/web/routes/libraries.py`
- Test: `tests/unit/test_safe_path.py`, `tests/integration/test_storage.py`, `tests/integration/test_libraries_api.py`

**Interfaces:**
- Consumes: `require_admin`, `JobQueue`, `ComicSource`
- Produces:
  - `resolve_inside(root: Path, relative: str) -> Path`, raising `PathOutsideRoot`
  - `DiskFile(relative_path: str, disk_path: str, size: int, mtime_ns: int)`
  - `Storage`, a protocol: `check() -> StorageStatus{OK, OFFLINE, SIGN_IN_NEEDED}`, `folders(path: str) -> list[str]`, `walk() -> Iterator[DiskFile]`, `source(disk_path: str) -> ComicSource`. `walk` raises `StorageUnavailable` if any folder can't be listed.
  - `LocalStorage(root: Path)`, and `storage_for(library) -> Storage`, the only way other code reaches library files
  - `GET /api/folders?path=` -> `{path, folders: [{name, path}], mounted: bool}`
  - `GET|POST /api/libraries`, `PATCH|DELETE /api/libraries/{id}`, `POST /api/libraries/{id}/scan`
  - Library JSON: `{id, name, type, path, status, writable, writable_reason, comic_count, pending_missing}`

- [ ] **Step 1: Write the failing tests**

```python
@pytest.mark.parametrize("bad", ["..", "a/../../etc", "/etc", "link-to-outside", "a\x00b"])
def test_paths_outside_root_are_refused(root, bad):
    with pytest.raises(PathOutsideRoot):
        resolve_inside(root, bad)

@pytest.mark.parametrize("storage", [local_storage])               # plan 2 adds rclone to this list
def test_storage_contract(storage): ...                           # walk, folders, seek and read, missing file, unlistable folder
def test_picker_lists_only_visible_folders(admin_client): ...     # no files, no dot-folders
def test_nothing_mounted_is_reported(admin_client): ...           # mounted is False
def test_overlapping_library_is_refused(admin_client): ...        # parent, child and same path -> 409
def test_read_only_folder_is_accepted_with_reason(admin_client): ... # 201, writable False, reason set
def test_adding_a_library_queues_a_scan(admin_client, queue): ...
def test_deleting_a_library_keeps_its_files(admin_client): ...    # rows gone, files on disk unchanged
```

- [ ] **Step 2: Run them.** `uv run pytest tests/unit/test_safe_path.py tests/integration/test_storage.py tests/integration/test_libraries_api.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** The write test creates and deletes a uniquely named `.tankobox-probe-*` file. An unreadable folder is refused with a message naming `PUID` and `PGID`.
- [ ] **Step 4: Run them.** Expected: PASS.
- [ ] **Step 5: Commit.** `feat(libraries): add libraries and folder picker`

### Task 11: Scanner

**Files:**
- Create: `src/tankobox/domain/scan_plan.py`, `src/tankobox/application/{scanning,images}.py`
- Test: `tests/unit/test_scan_plan.py`, `tests/integration/test_scanning.py`

**Interfaces:**
- Consumes: `Storage`, `DiskFile`, `open_comic`, `parse_comicinfo`, `parse_filename`, `merge_scan`, `JobContext`
- Produces:
  - `plan_scan(known: list[KnownComic], found: list[DiskFile], root_ok: bool) -> ScanPlan(offline: bool, to_read: list[DiskFile], vanished: list[int])`
  - `match_moves(new: dict[str, str], left: dict[int, str], missing: dict[int, str]) -> dict[str, int]`, mapping path to comic ID using fingerprints. `left` holds the comics that left their path in this scan, including any waiting to be confirmed as missing, and `missing` those already missing. A path takes the one comic in `left` with its fingerprint, or, if `left` has none, the one in `missing`. Two or more in either, or two or more paths with the same fingerprint, are no move.
  - `needs_confirmation(total: int, missing: int) -> bool`, where `missing` counts only comics left after moves are matched
  - `make_cover(reader: ComicReader) -> bytes` and `save_cover(config_dir: Path, fingerprint: str, webp: bytes) -> Path`, in `images.py`; Task 12 uses them too
  - `find_comics(storage: Storage) -> Iterator[DiskFile]`
  - `scan_library(ctx: JobContext, payload: dict) -> None`, registered as job kind `scan`
  - `POST /api/libraries/{id}/confirm-missing`

**Order of work in a scan:** list files, plan, read changed files, match moves, check whether confirmation is needed, then mark missing comics. Missing is always last, so an interrupted scan can't mark anything missing. Confirmation is checked after moves, so renaming a large folder doesn't ask about comics that only moved.

**Covers:** the scan makes each cover while the comic is already open, so a cloud comic isn't opened twice. A cover that can't be made is logged and left for Task 12; it never makes a comic unreadable. Covers are WebP at quality 80, sized to fit within 300x450 without cropping or enlarging, and stored under `/config/thumbnails` by fingerprint.

- [ ] **Step 1: Write the failing planning tests**

```python
def test_unchanged_files_are_skipped(): ...
def test_empty_root_that_had_comics_is_offline():
    assert plan_scan(known(5), [], root_ok=True).offline
@pytest.mark.parametrize("total, gone, confirm", [(100, 21, True), (100, 20, False), (20, 9, False), (20, 10, True)])
def test_mass_disappearance_needs_confirmation(total, gone, confirm):
    assert needs_confirmation(total, gone) is confirm
def test_move_needs_exactly_one_missing_match():
    assert match_moves({"b.cbz": "f1"}, {7: "f1"}, {}) == {"b.cbz": 7}
    assert match_moves({"b.cbz": "f1"}, {7: "f1", 8: "f1"}, {}) == {}
    assert match_moves({"b.cbz": "f1", "c.cbz": "f1"}, {7: "f1"}, {}) == {}
    assert match_moves({"c.cbz": "f1"}, {8: "f1"}, {7: "f1"}) == {"c.cbz": 8}
    assert match_moves({"c.cbz": "f1"}, {8: "f1", 9: "f1"}, {7: "f1"}) == {}
```

- [ ] **Step 2: Write the failing scan tests**

```python
def test_moved_comic_keeps_progress(library, scan): ...
def test_scan_changes_no_library_files(library, scan): ...        # hash and mtime of the tree unchanged
def test_nfd_and_nfc_names_are_one_comic(library, scan):          # Review Focus 1
    ...                                                           # rename "が.cbz" NFC -> NFD: same id, PRESENT, page opens
def test_partly_copied_file_recovers(library, scan):              # Review Focus 2
    ...                                                           # truncated -> UNREADABLE; completed -> PRESENT, same id
    # run for a CBZ and a CBR: a cut CBR opens without an error, so a ZIP alone would miss it
def test_renaming_a_large_folder_asks_nothing(library, scan): ... # all comics moved: same ids, no confirmation
def test_scan_makes_covers_in_one_open(library, scan, spy_open): ... # each comic opened once, cover on disk
def test_failed_cover_leaves_the_comic_present(library, scan): ...
def test_share_lost_mid_scan_marks_nothing_missing(library, scan): # Review Focus 3
    ...                                                           # OSError during read: library OFFLINE, 0 MISSING
def test_returning_comic_becomes_present_again(library, scan): ...
def test_bad_file_does_not_stop_the_scan(library, scan): ...      # DONE_WITH_ERRORS, others imported
def test_image_folder_rules(library, scan): ...
    # 3 images -> comic; 2 images -> not; cover.jpg beside a CBZ -> not; parent of chapter folders -> each chapter
def test_ignored_folders_and_links(library, scan): ...            # .tankobox-trash, dot-folders, outside symlinks
```

- [ ] **Step 3: Run them.** `uv run pytest tests/unit/test_scan_plan.py tests/integration/test_scanning.py -v`. Expected: FAIL.
- [ ] **Step 4: Implement.** Commit to the database every 50 comics so results appear as they arrive. Check that the root is still readable before marking anything missing. The worker queues a scan per library every `scan_interval_minutes`, deduplicated by library.
- [ ] **Step 5: Run them.** Expected: PASS.
- [ ] **Step 6: Commit.** `feat(scan): scan libraries safely and follow moved files`

### Task 12: Covers and page images

**Files:**
- Create: `src/tankobox/web/routes/images.py`
- Modify: `src/tankobox/application/images.py`
- Test: `tests/integration/test_images.py`

**Interfaces:**
- Consumes: `Storage`, `open_comic`, `ComicReader.read_pages`, `make_cover`, `save_cover`, `JobQueue`
- Produces:
  - `GET /api/comics/{id}/cover` -> WebP, or 202 while it is being made
  - `GET /api/comics/{id}/pages/{index}?width=` -> image; allowed widths `800, 1200, 1600, 2400`, or omitted for the original
  - `GET /api/comics/{id}/pages` -> `[{index, width, height}]`

**Decisions:**
- Task 11 makes covers during a scan. This task serves them, and makes only the ones that are missing.
- When a comic is opened, all its pages are unpacked once with `read_pages` into `/config/cache/pages`, so solid RARs aren't unpacked again per page. The cache is limited to 2 GB, least recently used first.
- Images are never enlarged. Formats browsers can't show (JXL, BMP) are converted to WebP.
- Responses use an ETag from fingerprint, page and width, with `Cache-Control: private, max-age=31536000, immutable`. URLs carry the fingerprint as `v=`.

- [ ] **Step 1: Write the failing tests**

```python
def test_page_is_resized_but_never_enlarged(admin_client, comic): ...
def test_unlisted_width_is_refused(admin_client, comic): ...       # width=1234 -> 422
def test_broken_page_returns_placeholder(admin_client, comic_with_bad_page_3): # Review Focus 5
    ...  # page 3: 200, header X-Page-Error: 1, a valid image; pages 2 and 4 normal
def test_oversized_image_is_a_placeholder(admin_client): ...       # beyond max_pixels, no crash
def test_solid_rar_is_unpacked_once(admin_client, spy_extract): ... # 5 pages requested, 1 unpack
def test_cache_stays_under_its_limit(image_service): ...
def test_missing_comic_gives_a_clear_404(admin_client): ...
def test_requested_cover_goes_to_the_interactive_lane(admin_client, queue): ...
```

- [ ] **Step 2: Run them.** `uv run pytest tests/integration/test_images.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** Write cache files to a temporary name, then rename. The placeholder image says "This page can't be displayed".
- [ ] **Step 4: Run them.** Expected: PASS.
- [ ] **Step 5: Commit.** `feat(images): serve covers and pages`

### Task 13: Browse, search, progress and live updates

**Files:**
- Create: `src/tankobox/application/catalog.py`, `src/tankobox/web/routes/{comics,jobs}.py`
- Modify: `src/tankobox/application/scanning.py` (call `reindex`)
- Test: `tests/integration/test_catalog_api.py`, `tests/integration/test_scale.py`

**Interfaces:**
- Produces:
  - `GET /api/comics?library=&q=&series=&status=&sort=&order=&offset=&limit=` -> `{total, items}`; `sort` is `series`, `added`, `title` or `last_read`; `limit` is at most 200
  - `GET /api/series?library=&q=&offset=&limit=` -> `{total, items: [{series, count, unread, cover_comic_id}]}`
  - `GET /api/comics/{id}`: all fields with sources, file details, progress, `reading_direction`
  - `PUT /api/comics/{id}/progress {page, finished}`
  - `DELETE /api/comics/{id}`: allowed only when `MISSING`; removes the record
  - `GET /api/jobs`, `POST /api/jobs/{id}/cancel`, `POST /api/jobs/{id}/retry`
  - `GET /api/events`: server-sent `job` and `library` events
  - `reindex(session, comic_id)`, which this task adds to the scanner's transaction. A migration indexes comics already scanned.

- [ ] **Step 1: Write the failing tests**

```python
def test_series_sorts_by_volume_then_number(api): ...
    # manga: v1, v2 c10, v2 c11, then c12 with no volume; comics: 1, 1.5, 2, 10
def test_search_covers_every_listed_field(api): ...
    # series, title, number, publisher, creators, characters, tags, filename
@pytest.mark.parametrize("q", ['"', "a AND", "*", "進撃", "spider-man", "é"])
def test_odd_searches_never_fail(api, q): ...                      # 200
def test_accents_and_case_do_not_matter(api): ...                  # "asterix" finds "Astérix"
def test_japanese_partial_title_is_found(api): ...                 # "巨人" finds "進撃の巨人"
def test_reading_direction(api): ...                               # manga -> rtl; ComicInfo Manga=No -> ltr
def test_progress_is_clamped_and_finishes_on_last_page(api): ...
def test_present_comic_cannot_be_removed(api): ...                 # 409
def test_events_stream_reports_job_progress(api): ...

@pytest.mark.slow
def test_20000_comics_meet_targets(api_with_20000):
    assert timed(api_with_20000.get, "/api/comics?limit=200") < 0.5
    assert timed(api_with_20000.get, "/api/comics?q=spider") < 0.5
```

- [ ] **Step 2: Run them.** `uv run pytest tests/integration/test_catalog_api.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement.** User text is always quoted before reaching FTS5. Use the `unicode61 remove_diacritics 2` tokenizer with prefix matching, plus a second trigram table for text without spaces. Trigram needs three characters, so shorter Japanese searches fall back to `LIKE`. The scale test inserts rows directly, without making files.
- [ ] **Step 4: Run them.** `uv run pytest tests/integration/test_catalog_api.py tests/integration/test_scale.py -v`. Expected: PASS.
- [ ] **Step 5: Commit.** `feat(catalog): add browsing, search and progress`

### Task 14: Web app: setup, login and libraries

**Files:**
- Create: `web/` project, `web/src/{api,strings}.ts`, `web/src/routes/{setup,login,library}.tsx`, `web/src/components/{FolderPicker,JobStatus}.tsx`
- Test: `web/src/**/*.test.tsx`

**Interfaces:**
- Consumes: the APIs from Tasks 9, 10 and 13
- Produces: `api<T>(path, init?) -> Promise<T>`, which adds `X-Tankobox: 1`, throws `ApiError(status, message)`, and goes to login on 401; the `useEvents()` hook, which falls back to polling every 5 seconds and closes its connection while the tab is hidden

**Decisions:** generate types from FastAPI's schema with `openapi-typescript`; CI fails if they are out of date. If that tool doesn't accept TypeScript 7 yet, use the newest version it does. FastAPI serves `web/dist` with `app.frontend("/", directory=...)`.

- [ ] **Step 1: Write the failing tests** (Vitest and Testing Library)

```tsx
test("setup asks for the code from the container log and creates the admin")
test("after creating the account, asks where the library is")         // "On this computer"; "Cloud storage" is added in plan 2
test("with nothing mounted, shows the compose lines to add")       // contains "/libraries/comics"
test("folder picker works with only the keyboard")
test("choosing manga explains that it reads right to left")
test("read-only library shows the reason")
test("offline library shows a banner and keeps its comics visible")
test("mass disappearance asks before marking comics missing")      // shows the number affected
test("scan progress is announced to screen readers")               // role="status"
test("live updates stop in a hidden tab and catch up when shown")   // browsers allow 6 connections to a plain HTTP server
```

- [ ] **Step 2: Run them.** `pnpm --dir web test --run`. Expected: FAIL.
- [ ] **Step 3: Implement the screens.** Use the frontend-design skill for the visual direction, and support light and dark themes.
- [ ] **Step 4: Run them, plus `pnpm --dir web lint` and `pnpm --dir web build`.** Expected: PASS. Add all three to CI.
- [ ] **Step 5: Commit.** `feat(web): add setup, login and library screens`

### Task 15: Web app: browsing

**Files:**
- Create: `web/src/components/{CoverGrid,ComicList}.tsx`, `web/src/routes/comic.tsx`
- Modify: `web/src/routes/library.tsx`
- Test: matching `*.test.tsx`

**Interfaces:**
- Consumes: `/api/comics`, `/api/series`, cover URLs, and the grid settings from `docs/spikes/cover-grid.md`
- Produces: `CoverGrid({total, getItem, onOpen, onRangeChange})`

**Decisions** (measured in `docs/spikes/cover-grid.md`):
- Virtualize rows with an overscan of 4. Cells grow to fill the width on narrow screens; the slight softness there is accepted.
- Show the whole cover without cropping, on a plain background when it isn't 2:3.
- Show a plain placeholder until a cover is drawn.
- Remember the first item on screen, updated only by the user's scrolling, and return to it when the column count changes.
- Use one tab stop that moves with the arrow keys. Keep the focused row rendered with `rangeExtractor`, and focus the cell again after a column change.

- [ ] **Step 1: Write the failing tests**

```tsx
test("grid renders only visible rows for 20,000 comics")           // under 200 cover elements
test("arrow keys move focus and Enter opens")
test("focus survives scrolling away and a change of column count")
test("changing the column count keeps the first visible comic on screen")
test("an unusually shaped cover is shown whole")
test("a cover that isn't ready retries, then appears")              // 202 then 200
test("search waits 250 ms and ignores older replies")
test("view, sort and search are kept in the URL")
test("going back restores the scroll position")
test("missing and unreadable comics show a text label and reason")  // not colour alone
test("empty library and no search results have different messages")
```

- [ ] **Step 2: Run them.** `pnpm --dir web test --run`. Expected: FAIL.
- [ ] **Step 3: Implement.** Pages of 200 items load as they come into view.
- [ ] **Step 4: Run them.** Expected: PASS.
- [ ] **Step 5: Commit.** `feat(web): add cover grid, list and search`

### Task 16: Web app: reader

**Files:**
- Create: `web/src/reader/{spreads,usePreload,useReaderKeys}.ts`, `web/src/routes/reader.tsx`
- Test: `web/src/reader/*.test.ts`, `web/src/routes/reader.test.tsx`

**Interfaces:**
- Consumes: `/api/comics/{id}/pages`, page image URLs, `PUT .../progress`
- Produces: `buildSpreads(pages: PageSize[], mode: "single" | "double", direction: "ltr" | "rtl"): number[][]`; indexes are in left-to-right screen order

- [ ] **Step 1: Write the failing tests**

```ts
const tall = { width: 800, height: 1200 }, wide = { width: 1600, height: 1200 }
test("cover is alone, then pairs", () =>
  expect(buildSpreads([tall, tall, tall, tall], "double", "ltr")).toEqual([[0], [1, 2], [3]]))
test("wide page is alone", () =>
  expect(buildSpreads([tall, tall, wide, tall, tall], "double", "ltr")).toEqual([[0], [1], [2], [3, 4]]))
test("right to left swaps the pair on screen", () =>
  expect(buildSpreads([tall, tall, tall], "double", "rtl")).toEqual([[0], [2, 1]]))
```

```tsx
test("left arrow goes forward in right-to-left mode and back in left-to-right")
test("space, Page Down, Home, End, F and Escape work")
test("clicking or swiping either side turns the page")
test("the next two spreads are preloaded")
test("position is saved within 1 s and when leaving")
test("reopens where you stopped")
test("changing single or double keeps the current page")
test("a page error shows the placeholder and reading continues")
test("page changes are announced as 'Page 5 of 24'")
```

- [ ] **Step 2: Run them.** `pnpm --dir web test --run`. Expected: FAIL.
- [ ] **Step 3: Implement.** Modes are fit width, fit height and zoom from 50% to 400%. Choices are remembered per library type. Request the smallest allowed width that covers the screen and its pixel density. Save on leaving with `fetch(..., {keepalive: true})`.
- [ ] **Step 4: Run them.** Expected: PASS.
- [ ] **Step 5: Commit.** `feat(reader): add the comic reader`

### Task 17: Container and supervisor

**Files:**
- Create: `Dockerfile`, `entrypoint.sh`, `compose.example.yml`, `src/tankobox/supervisor.py`
- Test: `tests/unit/test_supervisor.py`, `tests/e2e/test_container.sh`

**Interfaces:**
- Produces: `tankobox serve`, the container's command; `supervise(commands: dict[str, list[str]], max_restarts=5, window_seconds=60) -> int`

- [ ] **Step 1: Write the failing tests**

```python
def test_restarts_a_crashed_process(): ...
def test_exits_with_1_after_too_many_crashes(): ...
def test_sigterm_stops_both_and_exits_0(): ...        # killed after 20 s if they ignore it
```

`test_container.sh` checks: `id -u` of both processes equals `PUID`; a mounted library is listed; `/api/health` returns 200; `docker stop` takes under 25 seconds; data survives recreating the container; running it with `--read-only` plus `/config` and a temporary `/tmp` works.

- [ ] **Step 2: Run the unit tests.** Expected: FAIL.
- [ ] **Step 3: Implement.** Build stages: web app, Python environment, final image. The final image installs `tini`, `unar` and nothing used only for building. `entrypoint.sh` fixes ownership of `/config` only, never `/libraries`, then drops to `PUID:PGID` with `setpriv`. Migrations run once in `serve`, before either process starts.
- [ ] **Step 4: Write `compose.example.yml`.** It binds to `127.0.0.1:8080`, sets `PUID`, `PGID` and `TZ`, and shows separate comics and manga mounts with comments.
- [ ] **Step 5: Run both.** `uv run pytest tests/unit/test_supervisor.py -v && bash tests/e2e/test_container.sh`. Expected: PASS. CI builds both processor types and runs the script on amd64 and arm64 runners.
- [ ] **Step 6: Commit.** `feat(container): package Tankobox as a multi-arch image`

### Task 18: End-to-end checks and documentation

**Files:**
- Create: `tests/e2e/*.spec.ts`, `CONTRIBUTING.md`, `ARCHITECTURE.md`, `docs/adr/0001-python-web-app.md`, `docs/adr/0002-sqlite-job-queue.md`
- Modify: `README.md`, `TODO.md`

- [ ] **Step 1: Write the end-to-end tests** (Playwright against the real container, in Chromium, Firefox and WebKit)

```ts
test("first run: code, admin, add library, scan, open a comic, read to the end")
test("manga library reads right to left and resumes where it stopped")   // generated files; no manga samples
test("moving a file on disk and rescanning keeps progress")
test("20,000 comics: grid usable within 2 s, preloaded page turn within 200 ms")
test("no serious axe violations on setup, library, comic and reader pages")
```

- [ ] **Step 2: Run them.** `pnpm --dir web e2e`. Fix what fails, adding a unit test for each bug found.
- [ ] **Step 3: Write the documents** from the templates in `~/.claude/templates/`. The README keeps its "Why Tankobox?" section, replaces the planning status, and covers install, sharing folders on Mac and Linux, `PUID`/`PGID`, HTTPS through a proxy, password reset and running tests.
- [ ] **Step 4: Try it with real files.** Rick points it at a **read-only** mount of a real library and reports anything wrong.
- [ ] **Step 5: Run the full suite.** Expected: all pass, with coverage at least 80%.
- [ ] **Step 6: Commit.** `docs: add install guide, architecture and decisions`. Then, with Rick's go-ahead, push and open a pull request into `develop` on GitHub.

---

## For later plans

Found in Part A. Nothing to do in this plan.

- **Plan 2 (cloud):**
  - Don't scan cloud libraries hourly. Listing 801 folders took about 4 minutes each time, at 4 folders at once.
  - iCloud gives no checksums, so a moved CBR or PDF that was never downloaded can't be recognized. Moved CBZs can be, from their index.
  - Turn on rclone's settings encryption with `rclone config encryption set`, and test it. Setting `RCLONE_CONFIG_PASS` alone left the file unencrypted.
  - For Google, the user pastes the final address back.
  - Decide how several libraries share the scan lane, since a first cloud scan can take 3 to 4 hours.
- **Plan 4 (converter):**
  - Tankobox unpacks CBRs itself and gives KCC a CBZ.
  - Add PySide6-Essentials, numpy and PyMuPDF to KCC's requirements, and set `PYTHON_CPU_COUNT` low; KCC used 2.5 GB of memory with no limit.
  - Settle Tankobox's licence before publishing an image with KCC, because PyMuPDF is AGPL.
- **Plan 5 (Comic Vine):** manga matching is unproven.

## Spec Coverage

| Spec section | Task |
|---|---|
| 5 Architecture, container folders, storage interface | 5, 8, 10, 17. rclone is added in plan 2. |
| 6 Data model | 5, 6, 7. Connections, match proposals, change journal, plugins and external IDs arrive with their own plans. |
| 7.1 First run and libraries | 9, 10, 14. The cloud choice is in plan 2. |
| 7.2 Scanning | 6, 7, 11 |
| 7.3 Browsing and search | 13, 15. Smart lists are in plan 6. |
| 7.4 Reader | 12, 16 |
| 7.10 Cloud storage | Spike in 4; the rest is plan 2, with file changes in plan 3 |
| 9 Jobs | 8, 13, 14. The rate-limit wait is first used in plan 2. |
| 11 Security | 7, 9, 10, 11, 17. Cloud sign-in is in plan 2; cleaning Comic Vine HTML is in plan 5. |
| 12 Quality targets | 1, 13, 18 |
| 13 Testing | Every task |
| 14 Spikes | 1, 2, 3, 4 |
| 7.5 to 7.9, 8, 10 | Plans 3 to 6 |
