# 12. The event store's interface, a failed write, and how `move` is counted

Date: 2026-12-27
Status: Accepted. Builds on ADR 0010 and amends one sentence of it, about recomputing `move`.

## Context
ADR 0010 says the server talks to an `EventStore` and appends before it changes memory. Building it raised three points that ADR 0010 leaves open or states loosely. It says `move` "is the number of distinct causes, not counting the automatic redeal after a throw-in". The server has never counted the deal that follows a scored hand either, and taking or leaving a seat has a cause but does not move the counter. ADR 0010 also says to keep the server's behaviour exact.

## Options considered
**The interface:** synchronous calls, simplest for a memory store; or `async` calls with a lock for each table. Crapless started synchronous and had to change when its database was across a network (its ADR 0015).

**A write that fails:** a `rejected` message, whose codes (`stale`, `illegal`, `not_started`) have none that means "not saved", and a new code would change protocol v1; or closing the socket with 1013, which protocol v1 already reads as "reconnect with backoff".

## Decision
- **`move` is the number of distinct causes with `origin: "seat"`, plus one for the first deal.** No other deal counts, and neither does taking or leaving a seat (`origin: "server"`). The server's behaviour is unchanged.
- **The interface is `async`:** `create_table`, `append` at an expected `seq`, `load` by code hash, `forget`. Each table has a lock held across deciding, storing and committing.
- **One commit holds the events, `move` and the seat records,** so they cannot disagree.
- **A table is stored when its first player sits,** with `table_opened` first. A failed write changes nothing and closes that socket with 1013.
- **`forget`** tells the store that an idle table has left memory. The memory store deletes it; a durable store keeps it.

## Why
The lock and the `async` calls cost little now and are awkward to add under a live database. 1013 needs no protocol change, and reconnecting gets the player the true view.

## Consequences
- A player whose move could not be saved sees a reconnect, not a message saying why.
- A database can commit and still fail to answer. The server then thinks the table is shorter than it is, and every later append is a `Conflict`. The Postgres slice must reload the table when that happens.
- The memory store holds every live table's log as well as its state. Its size has not been measured.
