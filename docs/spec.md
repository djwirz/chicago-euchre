# Spec: Chicago euchre table (draft, 2026-12-13)

## 1. What it is
A private, phone-first web table for the game in [rules.md](rules.md). One person shares a link, players take seats, and the server deals, enforces the rules and keeps score.

## 2. Decided by Dan
- Four players first, built so six can be added.
- Computer players are a stretch goal, after six seats.

## 3. First version
- Four seats, partners opposite.
- Deal, one round of bidding, going alone with the card swap, trick play, scoring, winning.
- The app offers only legal bids and cards.
- A dropped or locked phone rejoins the same seat and hand.
- The rules readable in the app.

Left out: computer players, accounts, matchmaking, chat, native apps, other variants.

## 4. Shape
| Part | Job |
|---|---|
| Rules engine (Python) | Pure functions: a game's events in, the next state and legal moves out. No network or storage (ADR 0004, 0005) |
| Server (Python, FastAPI) | Tables, seats, turns; builds each seat's view (ADR 0002) |
| Page (TypeScript) | Draws the view it is sent and sends intents (ADR 0003) |

Seat count, teams, deck and the alone swap are data the engine reads. Nothing assumes four.

Crapless is the nearest earlier project (join by link, seats, a server that owns the table, WebSockets). Copy its patterns, not its game code.

## 5. Settings
The points `rules.md` lists as still to confirm (winning score, what alone is worth, whether defenders score every trick, where alone ranks, when the bidder discards) are settings in the engine, so an answer from the family changes a value, not the code's shape.

## 6. Slices, each a fair place to stop
1. **Engine:** a whole four-seat game, with property tests. The six-seat deck is defined and dealt in tests.
2. **Server and protocol:** seats, turns, per-seat views, and a test that no view leaks a card. A test script fills the other seats with random legal moves.
3. **Table on a phone:** four people play one hand.
4. **A whole game:** score to 40, rejoin, survive a server restart, deploy.
5. **Six seats.**

Stretch, after slice 5: computer players. A sound one is a project of its own.

## 7. Open questions
1. ~~Is it played mostly from different places or around one table?~~ To start, everyone plays in the same place and nobody leaves mid-game (Dan, 2026-12-21). Rejoin stays, but showing who is away is not needed yet.
2. Where is a game stored so a restart keeps it, at no cost? Crapless keeps tables in memory only, which is not enough for a long game. Decide in slice 4, with an ADR.
3. ~~Which host?~~ Render's free tier, like Crapless (ADR 0009). AWS, with Dan's small credit, is the option if the game catches on.
4. ~~When someone leaves for good, can another person take the seat and hand?~~ Yes, anyone with the link, with the same hand and score (Dan, 2026-12-20; ADR 0008).
5. ~~In the alone swap, does the bidder choose discards before seeing the cards coming in?~~ Answered by Dan on 2026-12-15: they see every card first, then discard. Each partner chooses what to pass over. Recorded in `rules.md`.
