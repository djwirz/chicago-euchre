# 9. Host on Render's free tier, with tables in memory only

Date: 2026-12-21
Status: Accepted

## Context
Spec question 3 asked for a host. The game needs one small instance that keeps WebSockets open, at no cost. Dan has a small AWS credit but chose to start where Crapless runs (ADR 0009 there) and to spend effort on hosting only if the game catches on.

## Options considered
1. **Render free web service:** WebSockets, deploys from `main`, no disk, sleeps after 15 minutes without traffic.
2. **A Lightsail or EC2 instance on the AWS credit:** an always-on server with a disk. The credit expires and the instance then bills monthly, and nothing paid happens without Dan's go-ahead.
3. **AWS App Runner, or API Gateway WebSockets with Lambda:** no evidence of WebSocket support on the first; the second is stateless and would mean redoing the server (ADR 0008).

## Decision
Option 1. Deploy to Render's free tier from `main` after CI passes (`render.yaml`), serving the page and the socket from the same service. Keep tables only in memory.

## Why
It costs nothing, is already understood from Crapless, and everyone plays in the same room (spec question 1), so a sleeping or restarted server is a small risk for a game that is in use. The AWS option stays open.

## Consequences
- A deploy, restart or sleep resets every table. Render counts WebSocket messages as traffic, so a table in play does not sleep.
- The first visit after a quiet spell waits about a minute.
- Surviving a restart (spec slice 4) needs storage the free tier does not give. That needs its own ADR, and may be the reason to move.
- Saving state, or running more than one instance, needs a new ADR.
