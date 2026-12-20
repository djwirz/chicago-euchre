# 10. Games are stored as an event log in Postgres

Date: 2026-12-20
Status: Accepted

## Context
Spec question 2 asks where a game is kept so a restart does not lose it. ADR 0009 (Render free tier, tables in memory) says surviving a restart needs storage and its own ADR. ADR 0005 says a game is a list of events; ADR 0006 gives the engine `apply`, `reduce` and `fold`, so a game can be rebuilt by folding its events.

Dan has chosen, as deliberate over-engineered portfolio work, durable event-log rooms and later one Rust rules core (WebAssembly in the browser, a Python binding on the server). The shared event envelope is drafted by the Crapless session (Crapless ADR 0011, draft 1). This ADR adopts it and does not redefine it: two layers, a core output `{type, v, data}` and a stored envelope (`envelope`, `id`, `room`, `seq`, `recorded_at`, `type`, `v`, `cause`, `data`). It adds euchre's events and settles the points the draft leaves to euchre ([events.md](../events.md)).

Free-tier facts below were read from the hosts' docs and pricing pages on 2026-12-20. None was tried.

## Options considered
1. **Render's own free Postgres.** Same host, simple. Free instances expire 30 days after creation, are deleted after a 14-day grace unless upgraded, have no backups, and may be restarted at any time. A game store that is deleted monthly fails the point.
2. **Supabase free Postgres.** About 500 MB per project. Free projects are paused after about a week of low activity. A family game can easily sit untouched for a week, so the database would be asleep or need a manual restart.
3. **Neon free Postgres.** About 1 GB per project, compute suspends after about five minutes idle and wakes on the next query, and no expiry was found. The cost is a slower first query after quiet.
4. **A file on Render's disk (SQLite).** The free web service has no persistent disk (ADR 0009).
5. **Keep memory only and accept losses.** The status quo; fails slice 4.
6. **AWS (Lightsail, RDS) on Dan's credit.** The credit expires and the instance then bills; nothing paid without Dan's go-ahead (ADR 0009).

## Decision
Option 3, **Postgres on Neon's free plan**, reached from the Render service through a `DATABASE_URL` secret. A table's log is stored as rows and replayed on demand.

**Schema (shape, not final DDL):**
- `tables`: id (this is the envelope's `room`, a log id that is never the invite code), `code_hash`, `ref`, `config` and `settings` (JSON, as in force at table start), `rules_version`, `schema_version`, `status`, created and last-active times.
- `seats`: table id, seat, `token_hash`, name. Table codes and seat tokens are secrets (ADR 0008), so only hashes are stored; the server compares a hash of what it is shown.
- `events`: one row per stored envelope: `room`, `seq`, `id`, `envelope`, `recorded_at`, `type`, `v`, `cause` (JSONB), `data` (JSONB), and `hand` as a convenience column. Primary key (`room`, `seq`). `seq` is gapless per room from 1, as the envelope requires; the store appends an action's events in one transaction with an `expected_seq` check, so a gap, repeat or racing write fails instead of taking effect twice.

**`seq` and `move`.** They are different counters and both stay. `seq` counts events and is the storage key; one action makes several events. `move` is protocol v1's counter of accepted actions, which clients send back so a stale request is refused (ADR 0008). It is kept on the `tables` row, updated in the same transaction, and can be recomputed from the log: it is the number of distinct causes, not counting the automatic redeal after a throw-in (today the server increments `move` once per accepted action and once for the first deal, and not for redeals; the storage slice must keep that exact, and a test must pin it). Protocol v1 does not change.

**Write path.** The server applies the action in memory, appends the resulting events (wrapped in the envelope, with the action as `cause`) in one transaction, and only after the commit updates memory and sends views. If the append fails, the request is refused and memory is unchanged. The log is the truth. Dealing is recorded: `HandDealt` carries every hand, so a replay never reshuffles. The deck order is also the `body` of the deal's `cause`, as the envelope intends; the log is therefore wholly secret (below).

**Replay, not snapshots, to start.** In euchre the events are the source of truth (ADR 0005, 0006), where Crapless re-applies actions. On the first request for a table that is not in memory, load its rows and `fold` them from `new_game(config, settings)`. Because every `cause` holds the action, the loader also re-applies the actions and compares the events it derives with the stored ones, and a mismatch freezes the table read-only, as in Crapless. This is cheap and is the check that the Python and later Rust cores agree. A game to 40 is some hundreds of events, which should be small. That is a guess to be measured (see Performance). A snapshot after each finished hand is the named next step if replay proves slow; it would be a cache of the fold and never the source of truth.

**Settings in force.** The `tables` row and the first event (`chicago_euchre.table_opened`) record `TableConfig`, `Settings` and a rules version at table start. Replay uses those, never the current defaults. The rules points still to confirm (spec §5) stay values in `Settings`; a family answer changes the default for new tables only, so an old game replays as it was played.

**Hidden information.** The log holds every hand, and `cause.body` holds the deck order, so the whole log is secret and is never sent to a player (ADR 0005; invariants 1 and 2). Euchre does not add an `audience` field to the envelope: no event is ever shown to a player as stored, so there is nothing to filter per audience, and a per-event flag would invite a leak. If a finished game's history is ever shown, it will be built by a function from the log (as views are), after the game is over, in its own ADR. Players only ever receive a view built by the view function from the folded state. No endpoint, log line, `/healthz` or notice reads the log or shows a card. A test must fail if a stored payload path reaches a socket. The database holds hands in plain text; whether Neon encrypts at rest was not checked, and the data is a family card game, but it stays server-side and the connection string is a secret.

**What survives a restart.** The table, its settings, seats and their tokens, scores, every hand and the current hand. Everyone shows as `away` until their phone reconnects. What does not survive: open connections, a request in flight (the client resends after the next `view`), rate-limit buckets, and the in-memory public log, which is rebuilt from the events.

**What a rejoin does.** A known token resumes its seat, hand and score. An unknown token takes the lowest free seat, as in ADR 0008. After a restart the first rejoin loads the table; an unknown table code still closes with 4004, which now means "no such table", not "lost in a restart". A deploy is no longer a reason not to merge (runbook), though a move in flight at the instant of the restart can be lost and must be sent again.

**Memory and tests.** The server talks to an `EventStore` interface (create a table, append events at `seq`, load a table). There are two implementations: in memory, used by every unit test and when `DATABASE_URL` is unset (today's behaviour), and Postgres, tested against a real Postgres in CI. The engine stays pure and knows nothing of either.

**Retention.** Finished or idle tables are dropped from memory after the existing idle time and reloaded on demand. Rows are deleted after a retention period kept as a setting; the first value should be weeks, chosen by Dan. This keeps within the free size limit.

**Performance.** Dan wants real limits and failures found, so none are claimed here. To measure, in this order, with synthetic players only:
- Wake-up time of a suspended Neon database and the first move after it.
- Append latency per move, and its spread, from Render's region.
- Replay time against the number of hands in a game.
- How fast a stored game grows against the free size limit, and what the service does at the limit.
- Behaviour at the existing caps (200 connections, 200 tables) with the store on.

The load tool is `~/projects/bid-storm` (Go generator, recorded runs, checks, static site). A measurement slots in as a new euchre target: an adapter that opens tables and plays random legal games over `/ws` (the repo already has `scripts/random_players.py` as a model), records append and replay timings, and checks that every game resumes after a forced restart. Nothing is optimised before that run. That is its own slice, after the storage code.

**Rust core.** The log is JSON events with a schema version, so a Rust core can fold the same log. What the core's per-seat `view` must satisfy is in [events.md](../events.md). No Rust is decided or written here.

## Why
It is the only free option found that keeps a game for as long as the family leaves it, and the log is what ADR 0005 already chose. Recording the deal makes replay exact. Storing settings with the table keeps old games honest while the rules are still being confirmed. Hashing the secrets means a leaked database does not hand out seats.

## Consequences
- A second free service to depend on, with its own terms, a wake-up delay after quiet, and a size limit. If Neon's terms change, the `EventStore` interface and plain Postgres make a move a connection-string change. Moving to the AWS credit would need Dan's go-ahead.
- Not confirmed: Neon's current pricing page (older pages disagree on numbers), the real wake-up time, latency from Render's region to Neon, whether free databases are backed up, and encryption at rest.
- CI needs a Postgres, as a service container or similar.
- Events are never rewritten. A changed event shape needs a new version and a reader for the old one; stored games are checked by replaying them (ADR 0006).
- Folding an old game needs the rules version it was played under. For now a rules change that alters old results is a new rules version, not an edit.
- One server instance is still assumed (ADR 0009); two writers to one table would be refused on the `seq` key, but running several instances needs its own ADR.
- The runbook and ADR 0009's consequences about restarts change when the code lands.
