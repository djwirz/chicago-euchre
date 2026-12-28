# Protocol, version 1

One WebSocket at `/ws`, carrying one JSON object per text message. The definition is the Pydantic models in `server/src/chicago_euchre_server/messages.py` (ADR 0008). `server/protocol.schema.json` is generated from them and checked in CI:

```bash
cd server && uv run python scripts/protocol_schema.py
```

Every field is always present (`null` where there is no value), and unknown fields are refused.

## A connection
1. The client sends `hello`: `v: 1`, a display `name` (1 to 12 characters), the `table` code from the link (or `null` to open a new table) and the seat `token` it kept for that table (or `null`).
2. The server answers with a `view`. A code it does not know is refused (close 4004). A token it does not know gets the lowest free seat, with a `notice` saying why.
3. The client sends one request at a time and waits for the answer.
4. The server sends each connected seat its own new `view` whenever anything at the table changes.

A seat has one connection. A newer one takes it over and the older is closed. A table has four seats; the game starts when all four are taken, and the server deals.

## Client to server
| `type` | Fields | Meaning |
|---|---|---|
| `hello` | `v`, `name`, `table`, `token` | First message, once. |
| `bid` | `id`, `move`, `bid` | `bid` is `{tricks, trump, alone}`; `trump` is `C`, `D`, `H`, `S` or `null` for no-trump. |
| `pass` | `id`, `move` | Pass your turn to bid. |
| `give` | `id`, `move`, `cards` | Going alone: a sitting-out partner passes this many cards to the bidder. |
| `discard` | `id`, `move`, `cards` | Going alone: the bidder, having seen every card passed over, discards this many. |
| `play` | `id`, `move`, `card` | Play a card. |
| `leave` | `id` | Give up the seat. The server closes with 4002. |

- A card is `{rank, suit}`: rank 7 to 14 (11 jack, 12 queen, 13 king, 14 ace), suit `C`, `D`, `H` or `S`.
- `id` is chosen by the client, up to 64 characters. The server echoes it as `ack`.
- `move` is the `move` number from the latest `view`. A request for an earlier one is refused as `stale`.
- There is no seat in a request: the seat is the one the token holds.

## Server to client
**`view`** is the whole table as one seat may see it. Replace what you had.

| Field | Meaning |
|---|---|
| `token`, `table`, `ref` | The token is a secret that holds your seat. The table code is the invite link's secret. `ref` is the table's id in the server's logs; it lets nobody join. |
| `you` | Your seat, 0 to 3. Partners sit opposite: seats 0 and 2 against 1 and 3. |
| `ack`, `notice` | The `id` this answers (or `null` when someone else changed the table); something to show once. |
| `move` | The table's move number. Send it with your next request. |
| `phase` | `waiting` (fewer than four seated), `bid`, `give`, `discard`, `play` or `over`. |
| `hand` | **Your cards, and only yours.** |
| `legal` | What you may do now. `bid` and `play` entries carry the exact bid or card. `give` and `discard` carry a `count`: choose exactly that many cards from `hand`. Empty when it is not your turn. |
| `acting` | The seats that may act now. During the swap it can name more than one. |
| `dealer`, `scores`, `target` | Scores are per team (0 is seats 0 and 2). `target` is the winning score. |
| `high_bid`, `bidding`, `contract` | The best bid so far, each seat's bid or pass this hand, and the winning bid once bidding closes. |
| `trick`, `last_trick`, `last_trick_winner` | Cards played face up this trick and the last completed one. `last_trick` is kept across the deal, so after a hand's tenth trick it still holds that trick until a trick is completed in the next hand; tell a new trick from an old one by `trick` having just emptied, not by `last_trick` being set. |
| `players` | Per seat: `name` (`null` if empty), `away` (held, but no phone connected), `cards` (a count, never which), `sitting_out`, `dealer`. |
| `last_hand` | How the previous hand ended: a throw-in, or the contract, tricks taken per team, whether it was made, and the score change. |
| `winner` | The winning team once `phase` is `over`. |

A view never holds another seat's cards, the cards set aside by an alone swap, or discards. The cards a sitting-out partner passes over are in the bidder's `hand` once all have been given, and nowhere else.

**`rejected`** has `id`, `code` (`stale`, `illegal` or `not_started`) and `reason`, for showing to the player. Nothing changed.

## Close codes
Before closing, the server sends `{"type": "closing", "code": …, "reason": …}`. The client acts on that message and closes its own end. It cannot count on the close frame: the live host's proxy drops the ones the server sends (ADR 0015).

| Code | Meaning | What the client does |
|---|---|---|
| 1003, 1008, 1009 | Not a protocol message, too big, too many, or no `hello` in time | Reconnect with backoff |
| 1013 | Server busy, or the connection fell too far behind | Reconnect with backoff |
| 4000 | `hello` not understood, such as an older version | Ask for a reload |
| 4001 | The seat was opened somewhere else | Stay closed |
| 4002 | You left the table | Forget the seat |
| 4003 | The table is full | Stay closed |
| 4004 | No such table: never opened, expired, unreadable, or lost in a restart with no database | Offer a new table |

## Limits
Messages up to 4096 characters; about 10 a second per connection after a burst of 30; 200 connections and 200 tables per server. Tables with nobody connected for six hours are dropped when room is needed.
