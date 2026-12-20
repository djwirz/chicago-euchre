# 7. The engine and the server are two uv projects

Date: 2026-12-20
Status: Accepted

## Context
The engine (ADR 0004, 0006) must stay pure: no network, storage or clock. The server (ADR 0002) needs the engine, plus FastAPI and WebSocket libraries the engine should never depend on.

## Options considered
1. **Two projects, `engine/` and `server/`**, the server depending on the engine by path.
2. **One package with `engine` and `server` subpackages,** as Crapless does: one lock file, but nothing stops the engine importing the server.
3. **A uv workspace:** one lock file and separate projects, at the cost of moving the engine's lock file and its CI job.

## Decision
Option 1. `server/pyproject.toml` lists `chicago-euchre` (the engine) as an editable path dependency. The engine never imports the server. CI runs each project's checks in its own job.

## Why
The boundary is a directory and a dependency list, so the engine's purity is checked by its own test run, which has no web libraries installed.

## Consequences
- Two lock files to keep current.
- The engine needs no change when the server changes, and a later client in another language could reuse the engine's tests as a guide.
- If the two grow together awkwardly, moving to a workspace later is a small change.
