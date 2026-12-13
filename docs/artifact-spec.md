# Artifact spec: Chicago euchre

Drafted by Claude from Dan's answers on 2026-12-13; Dan to edit.

## One line
A private table on your phone for a family's bid euchre game: join by link, play, and the app keeps the rules and the score.

## Market skills it proves
A for-fun project, so this is a by-product and not the reason: real-time multiplayer over WebSockets, per-player hidden state, a rules engine with property tests, phone-first interface design. Not checked against `resume-score.json`.

## Problem and users
- Who has the problem: a family that likes this game.
- What they do today: play it from memory. Its rules were not written down, and no app found on 2026-12-13 plays the six-handed game.
- Why it matters: they can play when they aren't together, and the rules stop depending on who remembers them.

## Scope
- Must have: four seats; join by link; bidding, going alone with the card swap, trick play and scoring by `rules.md`; rejoin without losing a hand; the rules readable in the app.
- Nice to have: six seats (planned, and built for from the start), then computer players (a stretch goal).
- Non-goals (on purpose): money, accounts, public matchmaking, chat or voice, native store apps, other euchre variants.

## Success metric
Four people finish a game to 40 on their own phones, with no argument the app can't settle and no hand lost to a dropped connection.

## Constraints
- Time: no deadline; picked up when Dan likes.
- Budget: free tiers.
- Data: a display name and a seat. No accounts, email or tracking.
- Hosting: one small instance.

## Quality plan
- Tests: unit and property tests for the engine; integration tests for a table over WebSockets, including that no message carries another player's card; one end-to-end test with four browser players.
- Evals (AI features): none. A computer player, if built, is measured by win rate against a simple rule-based one.
- Observability: structured logs with table and hand ids (no names); counts of tables, hands, disconnects and errors.
- Accessibility and performance targets: ten cards readable and tappable on a small phone; suits told apart by shape as well as color.
- Security basics: unguessable table links, a per-seat token, input validation on every message, shuffling from a secure source, rate limits on joins and messages.
- CI/CD: lint, types, tests and gitleaks on every PR; deploy from `main`.

## Depth target
Current rung: 0 · Target rung: 3 (engineered)

## Build stack (in order)
1. Python rules engine.
2. FastAPI and WebSockets.
3. TypeScript phone front end.
