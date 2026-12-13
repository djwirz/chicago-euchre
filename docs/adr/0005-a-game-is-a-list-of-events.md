# 5. A game is a list of events

Date: 2026-12-13
Status: Accepted

## Context
A game to 40 takes many hands and should survive dropped phones and server restarts. Rules disputes need to be checked afterwards.

## Options considered
1. **Keep each game as its events** (deal, bid, swap, play) and work out the state from them.
2. **Keep only the current state:** simpler, but no history to replay or check.

## Decision
Option 1. Where the events are stored is decided later (spec question 2).

## Why
Rejoining, restarts, tests and "what happened on that hand" all come from the same list.

## Consequences
The log holds every hand, so it is never sent to a player as it is. Changing an event's shape needs care once games are stored.
