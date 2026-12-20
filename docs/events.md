# Euchre events and the per-seat view

Design for ADR 0010. It defines no envelope: the shared event envelope is drafted in the Crapless repo, and this page lists only euchre's event types and payloads as additions to it. When that draft is accepted, align the names here with it. Fields written "envelope" below stand for whatever it calls them; this page assumes only that each stored event has a table, a sequence number, a type, a schema version, a time and a payload.

## Event types
The ten game events are the engine's (`engine/src/chicago_euchre/model.py`). The others are written by the server. A card is `{rank, suit}` as in protocol v1.

| Type | Payload | Hidden? | Notes |
|---|---|---|---|
| `TableStarted` | `config` (seats, deck, swap per partner), `settings` (winning score, alone value, defenders score every trick, alone outranks ten), `rules_version`, `first_dealer` | no | First event. Replay builds the game from this, never from current defaults. |
| `SeatTaken` | `seat` | no | No token, no name in the log: those live in `seats`. |
| `SeatLeft` | `seat` | no | |
| `HandDealt` | `dealer`, `hands` (every seat's cards) | **yes** | Records the shuffle result, so replay never reshuffles. |
| `BidPlaced` | `seat`, `bid` | no | Face up. |
| `Passed` | `seat` | no | Face up. |
| `BiddingClosed` | `declarer` or null, `bid` or null | no | Null means everyone passed. |
| `CardsGiven` | `seat`, `cards` | **yes** | Alone swap: a sitting-out partner's cards to the bidder. |
| `Discarded` | `seat`, `cards` | **yes** | The alone bidder's discards. |
| `CardPlayed` | `seat`, `card` | no | Face up once played. |
| `TrickWon` | `seat`, `cards` | no | The trick was played face up. |
| `HandScored` | `deltas` per team | no | |
| `GameWon` | `team` | no | |

Seat joins and leaves are not engine events, so the engine never sees them; the server replays them only to rebuild who sits where.

### Hidden-card events
`HandDealt`, `CardsGiven` and `Discarded` carry cards that at least one seat must never see (invariant 1). Rules for them:
- Stored whole, in the clear, in the table's `events` rows.
- Read only by the server's replay and by tests. No view, log line, notice or endpoint copies their payload.
- A view is built from the folded state and the public facts only, never from a stored payload directly.
- The cards a sitting-out partner passes over become part of the bidder's hand only once all have been given (protocol.md); `CardsGiven` is not shown to anyone, including the bidder, as its own message.
- `Discarded` stays hidden for the rest of the game; the set-aside cards are never in a view (existing `test_views.py` checks this).

Face-up events (`BidPlaced`, `Passed`, `BiddingClosed`, `CardPlayed`, `TrickWon`, `HandScored`, `GameWon`) are safe to show, and `PublicLog` is rebuilt from them after a restart.

### Versioning
Each event carries a schema version. A changed shape is a new version plus a reader for the old one, never an edit (ADR 0006's consequence). `TableStarted.rules_version` is separate: it names the rules the game was played under.

## The per-seat `view(state, seat)` in a future Rust core
Design only. Today the function is `view_for` in `server/src/chicago_euchre_server/views.py`. If the core takes it over, it must satisfy the following, and the existing tests become the conformance tests, run against the core with the same inputs.

1. **Pure.** Same state and seat in, same view out. No clock, randomness or I/O.
2. **Independent of what the seat must not know.** The view is unchanged if every card that nobody has played face up, other than the seat's own hand, is replaced by another: other seats' hands, the set-aside cards, and taken tricks' contents. (`test_a_view_does_not_depend_on_other_seats_hands_or_discards`; its `scramble` helper becomes a core-side or harness-side generator.)
3. **Dependent on the seat's own hand,** and independent of the order of its cards, so the check above cannot pass by showing nothing. (`test_a_view_does_depend_on_your_own_hand`)
4. **Only own and face-up cards,** and card counts for the others. Legal actions offer only cards the seat holds. (`test_a_view_shows_only_your_cards_and_face_up_cards`)
5. **Empty before the game starts.** No cards, no legal actions. (`test_before_the_game_starts_a_view_holds_no_cards`)
6. **Same wire shape.** The view serialises to the protocol v1 `view` schema (`server/protocol.schema.json`), so the server wraps it with the per-connection fields (`token`, `table`, `ref`, `ack`, `notice`, `move`) and nothing else.
7. **Golden traces.** The Python engine and views are the oracle: for a set of seeded games, each action with the resulting events and all four seats' views is exported as JSON; the core must reproduce them exactly. The no-leak properties are then run over the core with its own random-state generator.

What is not decided: how the harness feeds states to a Rust function (JSON through the Python binding is the likely way), and whether `view` includes the seat occupants (names, `away`) or the server adds them. It is easier if the core gets only game state and the server adds occupants, as `view_for` takes them now.

## Performance
Where a measurement slots in is in ADR 0010. Nothing here is optimised ahead of it.
