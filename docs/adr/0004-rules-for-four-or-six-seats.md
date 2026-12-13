# 4. One rules engine for four or six seats

Date: 2026-12-13
Status: Accepted

## Context
Four players come first and six later. Six changes the deck (60 cards), the teams (three a side), the alone swap (two cards from each of two partners) and the card order (9, 8 and 7 appear).

## Options considered
1. **One engine that reads the table's shape as data.**
2. **A four-seat engine, generalised later:** faster now, with assumptions to dig out.
3. **Two engines:** most rules would be written twice.

## Decision
Option 1. The engine is a pure library. Seat count, teams, deck and swap sizes are data.

## Why
Dan asked for six to be planned for, and it is the part no existing app was found to do.

## Consequences
Six seats need tests from slice 1, before any page shows them.
