# ADR 0001: The application layer reaches the database only through its own interfaces

- **Status:** Accepted
- **Date:** 2026-12-22
- **Decided by:** Rick

## Context

The design spec separates domain, application and infrastructure code. The domain layer keeps to that, and `tests/unit/test_layers.py` enforces it. The application layer doesn't: its use cases build SQLAlchemy queries, hold SQLAlchemy sessions and catch SQLAlchemy errors. So their rules can't be tested without SQLite, SQL is spread across use cases, and nothing stops the two becoming more tangled.

## Decision

`application` depends only on interfaces it owns, in `application/ports/`, and imports nothing from `infrastructure` and no database library.

- A `UnitOfWork` gives the repositories of one transaction. It is generic over them, so each service sees only the ones it needs. `read()` keeps nothing, and is not a snapshot: a later query in it can see a newer commit. `write()` takes the write lock at the start, commits at the end and rolls back on any exception.
- Interfaces take and return plain values and frozen records. They are named for what the use case wants. There is no generic repository.
- Conditional writes stay one repository method, so the database still decides them.
- A database that could not do something now (full, read-only, failing) raises `DatabaseUnavailable`, which `application` owns, with the original error as its cause. A busy database raises its subclass `DatabaseBusy`, the only one answered with 503, and a full one `DatabaseFull`, answered with 507.
- `web`, `worker` and `cli` build the real implementations.

It was done in seven phases ([plan](../superpowers/plans/2026-12-22-application-ports.md)). A layer test checks the direction, with no exceptions.

## The shape

| Port (`application/ports/`) | What it gives | Implemented in `infrastructure/` |
|---|---|---|
| `unit_of_work` | `UnitOfWork`, `DatabaseBusy`, `DatabaseFull`, `DatabaseUnavailable` | `unit_of_work` |
| `login`, `jobs`, `libraries`, `catalog`, `scanning` | the repositories of one transaction | the `*_repository` modules, `search_index` |
| `folders` | `LibraryFolders`, the libraries folder | `library_folders` |
| `storage` | `Storage`, a library's files, and `Storages` | `storage` |
| `comics` | `ComicReader`, `OpenComic`, `ParseComicInfo` and the errors of reading | `archives/`, `comicinfo` |
| `images` | the page cache, cover store, drawing and JPEG XL decoder | `page_cache`, `image_drawing`, `jxl` |

Two things stay outside the ports. A cover is reached through the `Path` that `CoverStore` gives, and the note of a failed cover is kept beside it by the cover job. `ComicSource.local_path`, set for a comic on this computer, is also used past the port: to see whether the file changed while it was read, and to test for and list a folder of images.

## Alternative considered: keep SQLAlchemy in the application layer

**Pros**

- No extra layer: a use case and its queries are read in one place.
- SQLite is the only database planned, so the interfaces add no choice of database.
- Query features (conditional updates, `RETURNING`, window functions) are used directly.
- No work on code that already works, and no risk of changing what shares a transaction.

**Cons**

- Use cases can be tested only against SQLite, though a temporary database file is enough for that.
- Every use case depends on the schema and on the library.
- The layering the spec describes would hold for `domain` only, with nothing to enforce it elsewhere.

## Consequences

- Use cases can be tested without a database, and SQL is in one place.
- Only operational errors are translated. A corrupt file or a constraint error still surfaces as SQLAlchemy's own error.
- There is more code, and one real implementation behind each interface.
- In-memory implementations can drift from SQLite. Shared contract tests limit that, but can't show waiting or races, so those are still tested on SQLite.
- Search still relies on SQLite's full-text index. The interface hides that, but another database would need its own version.
