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

## The page
`web/` is built into `web/dist` during the same Render build and served by the server (ADR 0011). The first deploy with it is also the first time Render runs `npm`: if the build log says `npm: command not found`, Render's Python build has no Node. The previous deploy keeps running. Fix it before merging more, either by installing Node in `buildCommand` or by moving the page to its own static site (a new ADR).

To work on the page, develop against the deployed server, not a local one: `cp web/.env.example web/.env.development`, then `cd web && npm ci && npm run dev`. Tables opened that way are real tables on the live service.

## What the logs hold
One JSON line per event: tables opened and closed, connections, hands dealt, seats left, and errors. Each carries the table's short `ref` and a seat number. Logs never hold names, seat tokens, table codes or cards.

Render's free workspace keeps logs for a short while only (see Render's logging docs). Nothing here records the moves of a hand yet, so a disputed hand cannot be replayed from the logs. The engine can replay one from its events (ADR 0005); keeping them is slice 4.

## Privacy
`/healthz` holds totals only.
