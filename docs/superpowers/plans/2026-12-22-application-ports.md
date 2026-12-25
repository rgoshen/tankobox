# Application Ports Refactor Plan

**Goal:** The application layer depends only on interfaces it owns. It imports nothing from `infrastructure`, and no database library. Behaviour, the API, the schema and performance stay the same.

**Decided by Rick on 2026-12-22**, over keeping SQLAlchemy in the application layer. The reasons go in `docs/adr/0001-application-ports.md`.

**Status:** all seven phases are done. The layer test has no exceptions; the shape is in the decision record.

**When:** after Task 14, before Task 15. Each phase is its own pull request on the stack.

## Rules

- **Direction:** `web`, `worker` and `cli` build the real implementations and pass them in. `infrastructure` imports the interfaces from `application/ports/`. `application` imports only `domain`, itself, the standard library and libraries that do no input or output.
- **Plain records:** interfaces take and return frozen dataclasses or domain types. No database row, session, query or statement crosses them.
- **Named for the use case:** methods say what is wanted (`claim_next(lane, worker_id)`), not how to query. No generic `Repository[T]`, and nothing that isn't called.
- **One unit of work:** `UnitOfWork.read()` and `UnitOfWork.write()` are context managers that give the repositories for one transaction. `UnitOfWork` is generic over them: each use case names the repositories it needs. `read()` is not a snapshot. `write()` takes the write lock at the start, commits at the end, and rolls back on any exception. Work that is atomic today stays in one `write()`.
- **Conditional writes stay in the database.** Checks such as "claim if still queued" or "delete if still missing" are one repository method, not a read followed by a write in the application.
- **Errors:** a database that could not do something now raises `DatabaseUnavailable`, which `application` owns, with the original error as its cause. A busy database raises its subclass `DatabaseBusy`, answered with 503 `database_busy`, and a full one `DatabaseFull`, answered with 507 `disk_full`; anything else is still a 500.
- **Tests:** existing tests must pass with only their setup changed. A changed assertion is a behaviour change and needs a reason in the pull request. Add in-memory versions only for use cases that gain a fast unit test (login, jobs, libraries), and run one shared set of contract tests against both versions. Scanner, search and move tests keep using real SQLite, because what they check depends on it.
- **Enforcement:** `tests/unit/test_layers.py` checks `application` as it does `domain`, with a list of modules not converted yet. Each phase shortens the list, and the last one deletes it.

## Phases

| # | Pull request | Moves behind interfaces | Main risk |
|---|---|---|---|
| 1 | Groundwork and login | Unit of work, `DatabaseBusy`, layer check, decision record; admins, login sessions, setup code | Atomic setup and login limits |
| 2 | Jobs | Queue, items, claims, heartbeats, `raise_if_cancelled` | Races between web and worker |
| 3 | Libraries | Libraries, overlap check, counts, missing-comic approval | Removing a library while it is scanned |
| 4 | Browsing and search | Lists, series, progress, search index | Speed at 20,000 comics |
| 5 | Covers and pages | Comic lookups, page cache, JPEG XL tool, drawing | Memory limits and shutdown |
| 6 | Scanner | Known comics, moves, fields, indexing | Moves stay in one transaction, lock time |
| 7 | Finish | `Storage` and `ComicReader` interfaces move to `application/ports/`, the libraries folder's disk checks behind `LibraryFolders`; the exception list goes | Import cycles |

## Checks for every phase

- The full test suite, ruff and `mypy --strict`, with coverage no lower than before.
- Phase 4: the 20,000-comic timings, before and after. Phase 6: 3,000 scan fuzz trials, and the lock time for 20,000 moved comics.
- An independent review that compares old and new transactions one by one.

## Gaps and trade-offs

- There is one real implementation, so this adds a layer without adding a database choice. It buys use cases that can be tested alone, and one place for SQL.
- Search relies on SQLite's full-text index. The interface hides that, but another database would still need its own version of it.
- In-memory versions can drift from SQLite. The shared contract tests limit that. They can't show waiting or races, so those are tested on SQLite only.
- Pillow stays out of `application` too: drawing moves to `infrastructure` in phase 5.
