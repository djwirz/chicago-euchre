"""A stored log back into a table (ADR 0010, ADR 0014).

Every action is applied again by the engine and its events compared with the stored ones, so a
log is only played on from if this code would have written it. What is read here holds every
hand: an `Unreplayable` says where and in a word why, never what.
"""

from __future__ import annotations

from dataclasses import dataclass
from itertools import groupby
from typing import Any

from chicago_euchre import (
    FOUR,
    Action,
    Bid,
    Card,
    Deal,
    Discard,
    Give,
    Pass,
    PlaceBid,
    Play,
    Rank,
    Settings,
    State,
    Suit,
    apply,
    new_game,
)

from .envelope import PREFIX, RULES_VERSION, Cause, config_data, event_entry, settings_data
from .store import ENVELOPE_VERSION, Loaded, SeatRecord, Stored
from .views import SUITS, PublicLog

_SEAT_EVENTS = {"seat_join": PREFIX + "seat_taken", "leave": PREFIX + "seat_left"}


class Unreplayable(Exception):
    def __init__(self, why: str, seq: int = 0) -> None:
        super().__init__(f"{why} at {seq}")
        self.why = why
        self.seq = seq


@dataclass
class Replayed:
    settings: Settings
    state: State | None
    log: PublicLog
    move: int
    seq: int
    seats: tuple[SeatRecord, ...]


def _card(data: dict[str, Any]) -> Card:
    return Card(Suit(SUITS.index(data["suit"])), Rank(data["rank"]))


def _action(type_: str, seat: int, body: dict[str, Any]) -> Action:
    match type_:
        case "deal":
            return Deal(seat, tuple(_card(c) for c in body["order"]))
        case "bid":
            bid = body["bid"]
            trump = None if bid["trump"] is None else Suit(SUITS.index(bid["trump"]))
            return PlaceBid(seat, Bid(bid["tricks"], trump, bid["alone"]))
        case "pass":
            return Pass(seat)
        case "give":
            return Give(seat, tuple(_card(c) for c in body["cards"]))
        case "discard":
            return Discard(seat, tuple(_card(c) for c in body["cards"]))
        case "play":
            return Play(seat, _card(body["card"]))
    raise ValueError("unknown action")


def replay(loaded: Loaded) -> Replayed:
    """Raises `Unreplayable` if the log is not one this code would have written."""
    table, events = loaded.table, loaded.events
    if table.rules_version != RULES_VERSION:
        raise Unreplayable("rules_version")
    if table.config != config_data(FOUR):
        raise Unreplayable("config")
    for seq, e in enumerate(events, start=1):
        if (e.seq, e.room, e.envelope, e.v) != (seq, table.id, ENVELOPE_VERSION, 1):
            raise Unreplayable("envelope", seq)

    seq = 1
    try:
        settings = Settings(**table.settings)
        if settings_data(settings) != table.settings:
            raise Unreplayable("settings")
        opened = events[0]
        first_dealer = opened.data["first_dealer"]
        if (opened.type, opened.data) != (
            PREFIX + "table_opened",
            {
                "config": table.config,
                "settings": table.settings,
                "rules_version": table.rules_version,
                "first_dealer": first_dealer,
            },
        ):
            raise Unreplayable("opening", seq)

        state: State | None = None
        log = PublicLog()
        move = 0
        held: set[int] = set()
        for _, group in groupby(events[1:], key=lambda e: e.cause["id"]):
            stored: list[Stored] = list(group)
            seq, by = stored[0].seq, stored[0].cause
            seat = int(by["seat"].removeprefix("s"))
            if by["type"] in _SEAT_EVENTS:
                (only,) = stored
                if (only.type, only.data) != (_SEAT_EVENTS[by["type"]], {"seat": seat}):
                    raise Unreplayable("events_differ", seq)
                if (by["type"] == "seat_join") == (seat in held) or not 0 <= seat < FOUR.seats:
                    raise Unreplayable("seats", seq)
                held ^= {seat}
                continue
            action = _action(by["type"], seat, by["body"])
            opening = state is None
            if opening:
                if not isinstance(action, Deal):
                    raise Unreplayable("events_differ", seq)
                state = new_game(FOUR, settings, first_dealer)
            assert state is not None
            state, happened = apply(state, action)
            cause = Cause(**{**by, "seat": seat})
            derived = [event_entry(x, cause) for x in happened]
            if [(e.type, e.data, e.cause) for e in stored] != [
                (d.type, d.data, by) for d in derived
            ]:
                raise Unreplayable("events_differ", seq)
            log.record(happened, state)
            # ADR 0012: the causes a seat sent, plus one for the first deal.
            move += by["origin"] == "seat" or opening
    except (AttributeError, IndexError, KeyError, TypeError, ValueError) as error:
        raise Unreplayable("unreadable", seq) from error

    if move != loaded.move:
        raise Unreplayable("move", len(events))
    if held != {s.seat for s in loaded.seats}:
        raise Unreplayable("seats", len(events))
    return Replayed(settings, state, log, move, len(events), loaded.seats)
