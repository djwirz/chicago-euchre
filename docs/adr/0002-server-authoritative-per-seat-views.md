# 2. The server owns the table and sends each seat its own view

Date: 2026-12-13
Status: Accepted

## Context
Players share a game in which each hand is secret. Phones drop and reconnect.

## Options considered
1. **Server-authoritative state**, with a separate view built for each seat.
2. **Send the whole state and hide cards in the page:** less code, but anyone can read every hand.
3. **A hosted realtime backend:** quick to start, but the rules and secrecy end up shaped by the vendor.

## Decision
The server holds each table. Clients send intents over a WebSocket. The server answers each seat with only what that seat may see.

## Why
Secrecy is enforced in one place and can be tested. A reconnect is just a fresh view.

## Consequences
- Play needs a connection.
- There is no single broadcast message; every update is built per seat.
