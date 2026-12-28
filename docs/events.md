# Euchre events and the per-seat view

Design for ADR 0010. This page adopts the shared envelope (draft 1, from the Crapless session's ADR 0011) and does not redefine it. Two layers:

- **Core output**, deterministic, what the rules core returns and golden traces compare: `{type, v, data}`.
- **Stored envelope**, added by the room runtime when it appends: `envelope`, `id`, `room`, `seq`, `recorded_at`, `type`, `v`, `cause`, `data`.

Euchre's types are namespaced `chicago_euchre.<name>`, all at `v` 1 for now. If the envelope draft changes before it is accepted, align this page with it.

## Fit with the envelope, and where euchre differs
| Point | Euchre |
|---|---|
| `room` | The `tables.id` log id. The invite code is a different secret and is stored hashed. |
| `seq` | Gapless per room, from 1, the storage key. **Not** protocol v1's `move`, which counts accepted actions and stays as it is (ADR 0010 says how they relate). |
| `cause.seat` | An opaque id, `s0` to `s5`. Inside `data` the engine's integers (`seat`, `team`) stay as they are: they are euchre's own fields. |
| `cause.body` | The engine action. For the deal it holds the shuffled deck order, which the server supplied; replay needs no random source. |
| `cause.origin` | `seat` for a player's action; `server` for the deal, the automatic redeal after a throw-in, and a seat joining or leaving by token. |
| `cause.request_id` | The client's `id`, kept so a resent request is not applied twice after a restart. |
| No secrets | No tokens, names or invite codes in any event, as the envelope says. **Cards are a different kind of secret:** see below. |
| Replay | The events are the source of truth (ADR 0005); actions in `cause` are re-applied as a check, and a mismatch freezes the table read-only. |
| `audience` field | Not added. The draft left it to euchre. The whole log is server-only, so no event has an audience; a per-event flag would only make a leak possible. |

Pushback on one point in the draft: "no secrets" covers tokens, names and codes, but euchre's log is secret by its nature (hands and the deck order). The rule that matters here is the one in ADR 0010: the log is never sent, shown or logged, and views are built from folded state.

## `cause`
`{id, origin, seat, type, body, request_id}`, shared by every event of one action. `request_id` is null unless a client sent the action. Cards and bids are as in protocol v1.

| `type` | `origin` | `seat` | `body` |
|---|---|---|---|
| `open_table` | server | null | `{}` |
| `seat_join` | server | the seat taken | `{}` |
| `leave` | server | the seat given up | `{}` |
| `deal` | server | the dealer | `{order}`, the whole deck |
| `bid` | seat | the bidder | `{bid}` |
| `pass` | seat | who passed | `{}` |
| `give`, `discard` | seat | whose cards | `{cards}` |
| `play` | seat | who played | `{card}` |

In `table_opened`, `config.deck` is a list of `{rank, copies}`, the copies of that rank in each suit.

## Event types
The ten game events are the engine's (`engine/src/chicago_euchre/model.py`), one core output each. The first, and the last two, are written by the server. A card is `{rank, suit}` as in protocol v1.

| Type | `data` | Hidden? | Notes |
|---|---|---|---|
| `chicago_euchre.table_opened` | `config` (seats, deck, swap per partner), `settings` (winning score, alone value, defenders score every trick, alone outranks ten), `rules_version`, `first_dealer` | no | First event of a room (the envelope's opening event). Replay builds the game from this, never from current defaults. |
| `chicago_euchre.hand_dealt` | `dealer`, `hands` (every seat's cards) | **yes** | Also derivable from the deck order in its cause; both are kept and checked against each other. |
| `chicago_euchre.bid_placed` | `seat`, `bid` | no | Face up. |
| `chicago_euchre.passed` | `seat` | no | Face up. |
| `chicago_euchre.bidding_closed` | `declarer` or null, `bid` or null | no | Null means everyone passed. |
| `chicago_euchre.cards_given` | `seat`, `cards` | **yes** | Alone swap: a sitting-out partner's cards to the bidder. |
| `chicago_euchre.discarded` | `seat`, `cards` | **yes** | The alone bidder's discards. |
| `chicago_euchre.card_played` | `seat`, `card` | no | Face up once played. |
| `chicago_euchre.trick_won` | `seat`, `cards` | no | |
| `chicago_euchre.hand_scored` | `deltas` per team | no | |
| `chicago_euchre.game_won` | `team` | no | |
| `chicago_euchre.seat_taken` | `seat` | no | Runtime event, origin `server`. No token or name: those live in `seats`. |
| `chicago_euchre.seat_left` | `seat` | no | Runtime event. |

Canonical order: an event holding several cards keeps the engine's order (`hands` by seat, cards as dealt or chosen). A trick's `cards` are in play order.

### Hidden-card events
`hand_dealt`, `cards_given` and `discarded` (and the deal's `cause.body`) carry cards that at least one seat must never see (invariant 1). Rules:
- Stored whole, in the clear, in the room's `events` rows.
- Read only by the server's replay and by tests. No view, log line, notice or endpoint copies their payload.
- A view is built from the folded state and public facts, never from a stored event directly.
- The cards a sitting-out partner passes over join the bidder's hand only once all are given (protocol.md); `cards_given` is never shown as a message of its own, even to the bidder.
- `discarded` stays hidden for the rest of the game; set-aside cards are never in a view.

Face-up events are safe to show; `PublicLog` is rebuilt from them after a restart. "Safe to show" is a property of the event, not a field on it.

### Versioning
A changed field set is a new `v` with a reader for the old one; a stored log is never rewritten. `table_opened.rules_version` is separate: it names the rules the game was played under.

## The per-seat `view(state, seat)` in a future Rust core
Design only. Today the function is `view_for` in `server/src/chicago_euchre_server/views.py`. If the core takes it over, it must satisfy the following, and the existing tests become the conformance tests, run against the core with the same inputs.

1. **Pure.** Same state and seat in, same view out. No clock, randomness or I/O.
2. **Independent of what the seat must not know.** The view is unchanged if every card nobody has played face up, other than the seat's own hand, is replaced by another: other seats' hands, the set-aside cards, taken tricks' contents. (`test_a_view_does_not_depend_on_other_seats_hands_or_discards`; its `scramble` helper becomes a generator on the harness or core side.)
3. **Dependent on the seat's own hand,** and independent of its order, so the check above cannot pass by showing nothing. (`test_a_view_does_depend_on_your_own_hand`)
4. **Only own and face-up cards,** and counts for the others. Legal actions offer only cards the seat holds. (`test_a_view_shows_only_your_cards_and_face_up_cards`)
5. **Empty before the game starts.** No cards, no legal actions. (`test_before_the_game_starts_a_view_holds_no_cards`)
6. **Same wire shape.** The view serialises to the protocol v1 `view` schema (`server/protocol.schema.json`); the server adds only the per-connection fields (`token`, `table`, `ref`, `ack`, `notice`, `move`).
7. **Golden traces.** The Python engine and views are the oracle: for seeded games, each action with its core outputs and all four seats' views is exported as JSON, with no `recorded_at` or other runtime field; the core must reproduce them exactly. The no-leak properties are then run over the core with its own random-state generator.

Not decided: how the harness feeds states to a Rust function (JSON through the binding is likely), and whether `view` includes occupants (names, `away`) or the server adds them. It is easier if the core gets only game state, as `view_for` takes occupants separately now.

## Performance
Where a measurement slots in is in ADR 0010. Nothing here is optimised ahead of it.
