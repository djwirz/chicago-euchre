# 8. The protocol sends each seat its whole view over one WebSocket

Date: 2026-12-20
Status: Accepted

## Context
ADR 0002 says the server owns the table and sends each seat only what that seat may see. Phones drop, sleep and resend. ADR 0003 asks for message types that cannot drift between Python and TypeScript. The deal, hidden hands and the alone swap make a leak the worst bug this app can have (invariant 1).

## Options considered
1. **The whole view for that seat after every change,** over one WebSocket.
2. **Deltas:** smaller, but a client that misses one is wrong until it resyncs, so a full view is needed anyway.
3. **HTTP requests plus a push channel:** two paths to keep in step.

For the types: Pydantic models with a generated schema, or hand-written types on both sides.

## Decision
- JSON over one WebSocket at `/ws`, with a version in the first message (`hello`).
- After any change the server sends each connected seat its own `view`. Nobody is sent a whole-table message.
- A secret seat token resumes a seat. A table code in the invite link is also secret. There are no accounts.
- Requests carry the `move` number from the latest view. A request for an earlier move is refused, so a retry can never take effect twice, even when a seat holds two identical cards.
- The seat comes from the token, never from the message.
- Pydantic models are the one definition. `server/protocol.schema.json` is generated from them and checked in CI. TypeScript types are generated from it in slice 3.
- Tables live in memory. A restart loses them; where games are kept is slice 4's decision.

## Why
A table is small, so full views cost little and make reconnecting the same as connecting. One function builds a view from the engine's state, so there is one place to test that nothing leaks.

## Consequences
- The server builds four views for every change, and each is tested to depend only on that seat's own cards and what is face up.
- A change that breaks old clients needs a new version number.
- The server deals every hand itself and straight away, so the result of the last hand travels in the next view (`last_hand`).
- A new joiner takes the lowest free seat, which may be one someone left, with its hand and score (Dan's answer on 2026-12-20).
