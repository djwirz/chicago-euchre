"""Fill seats at a table with players who make random legal moves.

    uv run python scripts/random_players.py wss://HOST/ws --seats 3

Opens a new table, seats that many bots and prints the table code, so people can take the
rest by link. Pass --table CODE to fill seats at an existing table instead. Bots play over the
real protocol, so this exercises a deployed server end to end. The bots keep playing until the
game ends.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import sys

import websockets

from chicago_euchre_server import messages as m
from chicago_euchre_server.bots import pick_request

NAMES = ["Bot A", "Bot B", "Bot C", "Bot D"]
PAUSE = 0.15  # seconds before each move


async def bot(
    url: str, name: str, table: str | None, ready: asyncio.Future[str], seed: int
) -> None:
    rng = random.Random(seed)
    sent = 0
    async with websockets.connect(url) as ws:
        await ws.send(
            json.dumps(
                {"type": "hello", "v": m.VERSION, "token": None, "table": table, "name": name}
            )
        )
        async for raw in ws:
            message = m.server_message.validate_json(raw)
            if isinstance(message, m.Closing):
                print(f"{name}: closed, {message.reason}", flush=True)
                return
            if isinstance(message, m.Rejected):
                continue
            if not ready.done():
                ready.set_result(message.table)
            if message.phase == "over":
                print(f"{name}: game over, team {message.winner} won", flush=True)
                return
            if message.you in message.acting and message.legal:
                await asyncio.sleep(PAUSE)  # a player, not a flood: the server rate-limits
                kind, fields = pick_request(message, rng)
                sent += 1
                await ws.send(
                    json.dumps(
                        {"type": kind, "id": f"{name}-{sent}", "move": message.move, **fields}
                    )
                )


async def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("url", help="the server's WebSocket address, ending in /ws")
    parser.add_argument("--seats", type=int, default=4, choices=range(1, 5))
    parser.add_argument("--table", help="a table code to join instead of opening a new table")
    args = parser.parse_args()

    loop = asyncio.get_running_loop()
    first: asyncio.Future[str] = loop.create_future()
    tasks = [asyncio.create_task(bot(args.url, NAMES[0], args.table, first, 0))]
    code = await first
    print(f"table code: {code}", flush=True)
    tasks += [
        asyncio.create_task(bot(args.url, NAMES[i], code, loop.create_future(), i))
        for i in range(1, args.seats)
    ]
    await asyncio.gather(*tasks)
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
