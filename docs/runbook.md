# Runbook

## Is it healthy?
- `/healthz` answers `{"status":"ok", ...}` with counts: tables, players connected, moves, rejected requests, disconnects and errors since the last restart. `errors` should be 0; if it is not, search the logs for `error`.
- The first visit after about fifteen quiet minutes takes about a minute while the server wakes.

## Releasing
Merging to `main` deploys once CI passes (`render.yaml`). A deploy restarts the server, so every table starts over. Do not merge while a game is being played.

## Setting it up (once)
1. In the Render dashboard choose **New → Blueprint** and connect the `chicago-euchre` repository. Render reads `render.yaml`.
2. Keep the plan on **Free**. Nothing here needs a paid plan.
3. When the first deploy is live, open `/healthz` on the service's address.
4. Smoke test from a laptop: `cd server && uv run python scripts/random_players.py wss://ADDRESS/ws --seats 4`. It prints a table code and plays until the game ends or you stop it.

## The store
With `DATABASE_URL` unset, which is how the service runs today, the log of each table is kept in memory and goes with a restart. With it set, the server writes to that Postgres and makes its tables there on start; if it cannot reach it, it does not start. The log line `{"event":"store","kind":...}` says which is in use. **Do not set it on Render yet:** nothing reads a table back after a restart, so it would store games nobody can reopen, and nothing deletes old rows.

The rows hold every hand. Treat the database and its connection string as secret.

To run the store's tests, point `CHICAGO_TEST_DATABASE_URL` at a throwaway Postgres you connect to directly, not through a pooler:

```bash
docker run --rm -d --name pgtest -e POSTGRES_PASSWORD=postgres -p 127.0.0.1:55432:5432 postgres:18
```

```bash
cd server && CHICAGO_TEST_DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:55432/postgres uv run pytest -q
```

## The page
`web/` is built into `web/dist` during the same Render build and served by the server (ADR 0011). Render's Python build has Node: the deployed service serves the built page (checked 2026-12-24). If a build ever fails with `npm: command not found`, the previous deploy keeps running; fix it before merging more, either by installing Node in `buildCommand` or by moving the page to its own static site (a new ADR).

To work on the page, develop against the deployed server, not a local one: `cp web/.env.example web/.env.development`, then `cd web && npm ci && npm run dev`. Tables opened that way are real tables on the live service.

## What the logs hold
One JSON line per event: tables opened and closed, connections, hands dealt, seats left, and errors. Each carries the table's short `ref` and a seat number. Logs never hold names, seat tokens, table codes or cards.

Render's free workspace keeps logs for a short while only (see Render's logging docs). Nothing here records the moves of a hand yet, so a disputed hand cannot be replayed from the logs. The engine can replay one from its events (ADR 0005); keeping them is slice 4.

## Privacy
`/healthz` holds totals only.
