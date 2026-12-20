# chicago-euchre

A phone-first web table for a family's version of bid euchre, played by four people, and later six. Join by link, take a seat and play; the app deals, holds everyone to the rules and keeps score. No accounts, no money.

**Status:** the rules engine (slice 1) is built: a pure Python library in [`engine/`](engine/) that plays a whole four-seat game and deals the six-seat deck. The server (slice 2) is in [`server/`](server/): tables, seats, turns and a per-seat view over one WebSocket ([protocol](docs/protocol.md)). No page yet. [Runbook](docs/runbook.md) for the deployed server.

Run its checks:

```bash
cd engine && uv sync && uv run pytest
cd ../server && uv sync && uv run pytest
```

- [Rules of the game](docs/rules.md)
- [Spec](docs/spec.md): first version, slices and open questions
- [Artifact spec](docs/artifact-spec.md)
- [Decisions](docs/adr/)

Built with [Claude Code](https://claude.com/claude-code), in the open.

[MIT license](LICENSE)
