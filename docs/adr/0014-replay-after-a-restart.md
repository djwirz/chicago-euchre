# 14. A table is read back by replaying its log, and expires after eight weeks

Date: 2026-12-28
Status: Accepted. Builds on ADRs 0010, 0012 and 0013.

## Context
ADR 0010 says a table that is not in memory is loaded on its first request by replaying its log, that a log which does not replay freezes the table "read-only", and that rows are deleted after a period Dan chooses. It leaves what a frozen table looks like to its players open, and the period.

## Options considered
**A log that does not replay:** show the table as it last read, with nothing playable, which needs the page to show a frozen state and protocol v1 has no way to say it; or treat it as gone, as Crapless does, keeping the rows.

**Retention:** some weeks since the last change; longer; or never, which runs into the free size limit some day.

## Decision
- **Replay** (`replay.py`): each stored action is applied again and the events must come out as stored. `seq`, `move`, the seats, the config, settings and `rules_version` are checked too. Stored settings are used, never the current defaults.
- **Load on first request,** shared by phones that arrive together. Only the token's hash is stored, so the server learns a token again when its phone shows it.
- **Frozen means nothing more is written.** The rows stay, marked, and the players get close code 4004, on which the page offers a new table. A database that cannot be reached freezes nothing: 1013.
- **A server whose copy is behind the log** (a `Conflict`) drops the table and closes its phones with 1013, so they reconnect to a fresh reading. A deploy can leave two servers running for a moment.
- **Eight weeks** since the last move or seat change, approved on 2026-12-28, as `CHICAGO_KEEP_DAYS`. Deleted when the server starts and daily after.
- **A recorded game is in the tests.** A change that alters what an old log means fails there.

## Why
Replaying through the engine needs no second way to build a table and proves the log as it reads it. Treating a frozen table as gone needs no protocol or page change.

## Consequences
- A change to the rules or to an event's shape freezes stored games unless `RULES_VERSION` is raised, which also freezes them, or the old behaviour is kept. There are no upcasting readers yet.
- A player at a frozen table is offered a new one without being told why.
- Any hello with a table code the server does not hold now asks the database. Random codes cost queries and keep a free database awake; only the connection limit and the per-connection rate limit stand in the way.
- A seat stored for a phone that never got its token (ADR 0013's gap) now survives a restart too.
- Replay runs on the event loop. A full game took under a tenth of a second on a laptop; on Render's free instance it has not been measured.
- Not tried: Neon, Render, a real phone.
