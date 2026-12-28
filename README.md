# chicago-euchre

A phone-first web table for a family's version of bid euchre, played by four people, and later six. Join by link, take a seat and play; the app deals, holds everyone to the rules and keeps score. No accounts, no money.

**Status:** set down for a while on 2026-12-28, with four-handed play live at <https://chicago-euchre.onrender.com/> and six seats next. Built and tested:

- the rules engine (slice 1, [`engine/`](engine/)): a pure Python library that plays a whole four-seat game and deals the six-seat deck;
- the server (slice 2, [`server/`](server/)): tables, seats, turns and a per-seat view over one WebSocket ([protocol](docs/protocol.md));
- the phone page (slice 3, [`web/`](web/)): join by link, bid, go alone, play, see the score, read the rules;
- storage (part of slice 4): each game is an event log in Postgres ([ADR 0010](docs/adr/0010-games-stored-as-an-event-log-in-postgres.md)), so a table survives a restart.

Scripted players have finished whole games against the live server. People have not yet played a whole game to 40 on the page, so slice 4 is not claimed. It runs on Render's free tier, so the first visit after a quiet spell can take up to a minute. See [where to pick it up](docs/spec.md#8-picking-it-up-again) and the [runbook](docs/runbook.md).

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
