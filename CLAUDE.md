# chicago-euchre: instructions for Claude

A phone-first web table for a family's bid euchre game: join by link, take a seat, and the app deals, enforces the rules and keeps score. Use they/them for Dan.

## Status
Slice 1, the rules engine, is in `engine/` (ADR 0006). Slice 2, the server and protocol, is in `server/` (ADRs 0007, 0008, `docs/protocol.md`). Slice 3 is two PRs: A deploys the server to Render's free tier (ADR 0009, `render.yaml`, `docs/runbook.md`), B is the phone page in `web/` (ADR 0011), in PRs: join and sit, bid, play a hand, alone and the whole game. Read `docs/spec.md` and `docs/rules.md` first.

Slice 3B is under way: join and sit first. Dan picks this up when they like; it has no place in a queue.

## How we work
- Pull requests only. Never push to `main`. Merged PRs are the project's record.
- Spec first, then one thin slice per PR. Start each slice in plan mode.
- Every decision that would be expensive to reverse gets an ADR in `docs/adr/`. ADRs are `Accepted` in the PR that adds them; supersede, never rewrite.
- When the spec and the code disagree, stop and ask.
- `docs/rules.md` is the source for how the game plays. Never settle a rules question from another euchre variant: ask Dan.
- Built with Claude Code in the open; the case study says how AI was used and where it was wrong.

## Constraints
- No money: nothing sold, nothing won, no ads.
- No personal details about the people it's built for.
- Free tiers first. Nothing paid without Dan's go-ahead.
- Secrets never in the repo, logs or PR text.
- Never employer code, data or names beyond what's public.
- Target depth: deployed, tests and CI, ADRs, observability.
- Numbers in docs: honest estimates in words, never false precision.
- Check current library and host docs before writing code. Don't rely on memory.
- Checks: in `engine/` and `server/`, `uv run ruff check`, `uv run ruff format --check`, `uv run mypy`, `uv run pytest`. After changing a protocol message, run `uv run python scripts/protocol_schema.py` in `server/`, then `npm run types` in `web/`. In `web/`: `npm run check`, `npm test`, `npm run build`.

## Invariants: never break these
1. **Hidden hands:** a player is only ever sent their own cards and the cards already played face up.
2. **The server decides:** dealing, legality, tricks and scores happen only on the server.
3. **Cards add up:** every card is in exactly one place, a hand, the current trick, a taken trick or set aside.
4. **Only legal moves:** a bid must raise, a player must follow suit, and only the seat whose turn it is can act.
