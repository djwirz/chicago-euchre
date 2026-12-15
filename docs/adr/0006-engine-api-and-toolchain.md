# 6. The engine's shape: one `apply`, one `reduce`, and a Python toolchain

Date: 2026-12-15
Status: Accepted

## Context
Slice 1 builds the rules engine that ADRs 0004 and 0005 describe. Its public shape will be copied by the server in slice 2, so it is costly to change later.

## Options considered
1. **Actions in, events out, one reducer.** `apply(state, action)` checks the action and returns the new state and the events it caused; `reduce(state, event)` is the only place state changes; `fold` rebuilds a game from its events.
2. **A game object that mutates itself:** shorter, but replaying a log and testing illegal moves both get harder.
3. **Only events, with no separate actions:** the server would have to check legality itself, against invariant 2.

Toolchain: uv for the environment, pytest and Hypothesis for tests, ruff for lint and format, mypy in strict mode for types. Python 3.12 or later, no runtime dependencies.

## Decision
Option 1. State, actions and events are frozen dataclasses. The caller brings the shuffled deck inside a `Deal` action, so the engine has no randomness, clock or I/O and the server chooses a secure source. Rules still to confirm are fields of a `Settings` value; the table's shape is a `TableConfig` with `FOUR` and `SIX` presets. Everything the engine does after a seat's action (bidding closing, a trick won, a hand scored, a game won) is an event it adds itself.

## Why
Replay, rejoin, restart and "what happened on that hand" all come from folding the same events. Legality lives in one function the server must call, so a client cannot skip it.

## Consequences
- The event log holds every hand, so it is never sent to a player as it is (ADR 0005); building each seat's view is slice 2.
- `legal_actions` lists every discard choice, which is some hundreds of options for an alone bidder, so a caller that only needs to validate should call `apply`.
- Changing an event's shape later means migrating stored games.
