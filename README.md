# chicago-euchre

A phone-first web table for a family's version of bid euchre, played by four people, and later six. Join by link, take a seat and play; the app deals, holds everyone to the rules and keeps score. No accounts, no money.

**Status:** in progress, not a whole game yet. Built and tested:

- the rules engine (slice 1, [`engine/`](engine/)): a pure Python library that plays a whole four-seat game and deals the six-seat deck;
- the server (slice 2, [`server/`](server/)): tables, seats, turns and a per-seat view over one WebSocket ([protocol](docs/protocol.md));
- the phone page (slice 3B, [`web/`](web/)), live at <https://chicago-euchre.onrender.com/>: join a table, take a seat, bid and play a hand, with a score board. It runs on Render's free tier, so the first visit can take about half a minute to wake it.

Going alone, with its card pass and discard, is on the page, and the rules are readable from every screen. Not built yet: restart-proof tables, and six seats. Playing a whole game to 40 on the page is slice 4's goal and is not claimed here. Tables live in the server's memory, so a deploy or restart clears them. Storing each game as an event log in Postgres is decided ([ADR 0010](docs/adr/0010-games-stored-as-an-event-log-in-postgres.md)) but not built. [Runbook](docs/runbook.md) for the deployed server.

Run its checks:

```bash
cd engine && uv sync && uv run pytest
cd ../server && uv sync && uv run pytest
cd ../web && npm ci && npm test
```

- [Rules of the game](docs/rules.md)
- [Spec](docs/spec.md): first version, slices and open questions
- [Artifact spec](docs/artifact-spec.md)
- [Decisions](docs/adr/)

Built with [Claude Code](https://claude.com/claude-code), in the open.

[MIT license](LICENSE)
