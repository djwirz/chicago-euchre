# 13. The Postgres store: async psycopg, and what happens when an answer is lost

Date: 2026-12-28
Status: Accepted. Builds on ADRs 0010 and 0012. Amends ADR 0012's consequence that the Postgres slice "must reload the table" on a `Conflict`.

## Context
ADR 0010 chose Postgres on Neon and ADR 0012 fixed the `EventStore` interface. A database across a network brings two problems memory does not have: it drops idle connections when it sleeps, and it can commit a write and fail to say so. Replaying a table from its log is not built yet, so a table cannot simply be reloaded. A slow write also widens a gap: a phone can go away while its first seat is being stored, leaving a seat whose token nobody was sent.

## Options considered
**Driver:** `psycopg` 3 `async`, matching the interface; `psycopg` synchronous on a thread pool, as Crapless does (its ADR 0015), which made sense there for a synchronous interface; an ORM, with nothing here to map.

**A lost answer:** reload the table from the log, which needs replay; stop the table, which loses a game that is safe in the database; or remember the unconfirmed change and ask the database later whether it landed.

## Decision
- **`psycopg` 3 `AsyncConnection` in a small pool** (`store_postgres.py`), with prepared statements off, for Neon's pooled URL (PgBouncer, transaction mode). Each try has a time limit.
- **One commit is one transaction.** It locks the table's row, checks `expected_seq`, inserts the events and replaces the seats and `move`.
- **A write that loses its connection is tried once more,** after the pool throws out dead connections. It counts as done if the first try turns out to have landed.
- **If that cannot be found out, the store raises `InDoubt`.** The player's socket closes with 1013 as for any failed write. The table keeps the change unmade and, before its next change or join, asks the store for the event by its id: present, the change is made in memory; absent, it is dropped. The interface gains `has`, and `open` and `close`.
- **A seat nobody can use is given up.** If the socket closes while a new seat is being stored, or a join turns out to have landed after its phone was turned away, the server writes an ordinary `seat_left`.
- **`DATABASE_URL` selects Postgres,** otherwise memory. The server makes its tables on start and does not start without its database.
- **Schema:** ADR 0010's shape, without the `hand` convenience column: nothing reads it, and the envelope does not carry a hand number.
- **CI runs the store's tests on `postgres:18`,** Neon's default version as of this date.

## Why
The interface was already `async`, so no thread pool is needed. Asking by event id keeps the log as the truth without needing replay, and costs nothing while the database is healthy.

## Consequences
- Until the next join or request, the other phones at a table do not see a change that was stored but unconfirmed.
- A phone that goes after its seat is stored but before the first view arrives can still leave a seat held. Closing that needs a protocol change, which is not proposed.
- `forget` keeps the rows, and nothing deletes them yet. A retention period is still to be chosen (ADR 0010).
- The tables are created if missing and never altered. A later schema change needs a migration.
- Not tried: Neon, a pooled URL, Render, a sleeping database. Write times have not been measured, and four connections is a guess.
