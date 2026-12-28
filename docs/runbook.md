# Runbook

## Is it healthy?
- `/healthz` answers `{"status":"ok", ...}` with counts: tables, players connected, moves, rejected requests, disconnects and errors since the last restart. `errors` should be 0; if it is not, search the logs for `error`.
- The first visit after about fifteen quiet minutes takes about a minute while the server wakes.

## Releasing
Merging to `main` deploys once CI passes (`render.yaml`); seen working on 2026-12-28. Afterwards, check on the service that the live commit matches `main`. If nothing deployed, check that Render's GitHub app has access to this repository, and deploy by hand: **Manual Deploy → Deploy latest commit**. A deploy restarts the server; the store below keeps the tables. Do not merge while a game is being played.

## Coming back after a break
- Open `/healthz` and wait up to a minute. Then open a table and check the log line says `PostgresStore`; if the server does not start, look at the database first, in Neon.
- Old tables will be gone after eight weeks without a move. That is expected.
- Both services are on free plans, which change. Check their current limits before relying on the ones written here.
- Run the checks in `README.md` from a fresh install before changing anything: versions will have moved.

## Setting it up (once)
1. In the Render dashboard choose **New → Blueprint** and connect the `chicago-euchre` repository. Render reads `render.yaml`.
2. Keep the plan on **Free**. Nothing here needs a paid plan.
3. When the first deploy is live, open `/healthz` on the service's address.
4. Smoke test from a laptop: `cd server && uv run python scripts/random_players.py wss://ADDRESS/ws --seats 4`. It prints a table code and plays until the game ends or you stop it.

## The store
With `DATABASE_URL` unset, the log of each table is kept in memory and goes with a restart. With it set, the server writes to that Postgres, makes its tables there on start, and reads a table back the first time someone opens its link after a restart. If it cannot reach the database, it does not start. The log line `{"event":"store","kind":...}` says which is in use: `MemoryStore` or `PostgresStore`.

The rows hold every hand. Treat the database and its connection string as secret: never in the repo, a log, an issue or a chat.

### Switching it on (done 2026-12-28)
The live service has `DATABASE_URL` set, to a Neon Free project in Oregon. The steps are kept for setting it up again.

What was checked: four scripted players made some moves, the service was restarted from the dashboard, and all four seats rejoined with the same hand, move and score (`table_restored` in the log). Later deploys the same day still started with `PostgresStore`. Not checked yet: a real phone, a game carried across a deploy, or one resumed after the service or database has gone to sleep.

The first deploy with the variable set timed out after fifteen minutes with no output from the app. Deploying again, unchanged, worked. The cause is not known.

1. **Make the database.** Sign in at neon.com (the Free plan asks for no card). Choose **New Project**, give it a name, and for **Region** pick **AWS US West (Oregon)**: the Render service was made with no region set, which Render puts in Oregon. A Neon project's region cannot be changed later. Keep **Postgres database** on and choose **Create project**.
2. **Copy the pooled connection string.** Choose **Connect**, leave **Connection pooling** on, and copy the string. The host name must contain `-pooler`.
3. **Give it to Render.** Pick a time when nobody is playing. Open the `chicago-euchre` service, then **Environment**, add a variable with the key `DATABASE_URL` and the string as its value, and choose **Save, rebuild, and deploy**. Do not put it in `render.yaml`.
4. **Check it started.** In the service's logs find `{"event":"store","kind":"PostgresStore"}`, and see that `/healthz` answers. If the deploy fails, the old one keeps running; check the string.
5. **Check a table survives.** Open a table on a phone. Fill the other seats with `uv run python scripts/random_players.py wss://ADDRESS/ws --table CODE --seats 3` from `server/`, where `CODE` is the table's code from its link, or with three more phones. Note your hand. Restart the service from its Render dashboard (or redeploy it), wait for `/healthz`, and reload the phone: same seat, same hand. The log shows `table_restored`.
6. A deploy by merge has kept `DATABASE_URL` each time so far. Render's docs do not promise that for a Blueprint sync, so after changing `render.yaml`, check the log line says `PostgresStore`.

To switch it off, delete `DATABASE_URL` and deploy. Tables go back to memory; rows already written stay in Neon until the project is deleted.

### While it is on
- **Kept how long:** a table is deleted eight weeks after its last move or seat change. To change that, set `CHICAGO_KEEP_DAYS` (a whole number of days, at least 1) on the service. Old rows go when the server starts and once a day while it runs; the log says `expired`.
- **A frozen table:** `table_frozen` in the logs means a stored game no longer replays, usually after a change to the rules or the server. The players are offered a new table. The rows are kept, marked `frozen`, until they expire. Once the cause is fixed, `UPDATE tables SET status = 'open' WHERE ref = '...'` in Neon's SQL editor lets it be read again.
- **Deploys:** a game survives one, though a move made at that instant may have to be made again. Merging during a game is then a small risk and not a lost game. Keep to "not while playing" until a game has been seen to survive a deploy.
- **Free limits:** Neon's Free plan gives about 1 GB of storage and 100 compute hours a month, and pauses the database after five quiet minutes, so the first move after a pause is slower. How much slower from Render has not been measured.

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

Render's free workspace keeps logs for a short while only (see Render's logging docs). The logs do not record the moves of a hand. The store's events do, once it is on (below).

## Privacy
`/healthz` holds totals only.
