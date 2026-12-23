# ADR 0003: Jobs are queued in the SQLite database

- **Status:** Accepted
- **Date:** 2026-12-22
- **Decided by:** the design spec's author (marked as their choice there), approved by Rick with the spec

## Context

Scans and cover drawing take too long to run inside a request. They run in a second process, which needs to be told what to do, report progress, and carry on after a restart. The whole install should stay one container with one folder of data.

## Decision

Jobs are rows in the same SQLite database as everything else, in WAL mode. The worker claims a job in a write transaction, keeps a heartbeat, and records progress and the items that failed. A job left by a stopped worker is run again. There is no message broker.

## Alternative considered: Redis with a task library

**Pros**

- Built for queues, with retries and scheduling ready made.
- Several workers on several machines.

**Cons**

- A second service to install, update, secure and back up.
- Progress and library changes would live in two stores that can disagree.
- More than one machine is not needed.

## Consequences

- One database to back up, and a job and the change it makes can be written together.
- SQLite allows one writer at a time, so writes must be short. A request that finds the database locked answers "busy" and is retried.
- Every job must be safe to run twice.
- The worker polls, so a job starts up to half a second after it is queued.
- The database must be on a local disk, not a network share.
