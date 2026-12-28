"""Engine actions and events as stored JSON (docs/events.md).

Pure functions. What they return holds hands and deck orders: it goes to the store and
nowhere else.
"""

from __future__ import annotations

import secrets
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from typing import Any, Literal

from chicago_euchre import Action, Card, Deal, Discard, Give, Pass, PlaceBid, Play, TableConfig
from chicago_euchre.config import Settings
from chicago_euchre.model import (
    BiddingClosed,
    BidPlaced,
    CardPlayed,
    CardsGiven,
    Discarded,
    Event,
    GameWon,
    HandDealt,
    HandScored,
    Passed,
    TrickWon,
)

from .store import Entry
from .views import bid_out, card_out

# Which rules a game was played under. Raise it when a change alters what old actions do.
RULES_VERSION = 1

PREFIX = "chicago_euchre."

Origin = Literal["seat", "server"]


@dataclass(frozen=True)
class Cause:
    """The action behind one or more events. They share its `id`."""

    id: str
    origin: Origin
    seat: int | None
    type: str
    body: dict[str, Any]
    request_id: str | None

    def data(self) -> dict[str, Any]:
        return {**asdict(self), "seat": None if self.seat is None else f"s{self.seat}"}


def cause(
    type_: str,
    *,
    origin: Origin,
    seat: int | None,
    body: dict[str, Any] | None = None,
    request_id: str | None = None,
) -> Cause:
    return Cause(secrets.token_hex(16), origin, seat, type_, body or {}, request_id)


def _card(card: Card) -> dict[str, Any]:
    return card_out(card).model_dump()


def _cards(cards: Iterable[Card]) -> list[dict[str, Any]]:
    return [_card(c) for c in cards]


def action_cause(action: Action, *, origin: Origin, request_id: str | None = None) -> Cause:
    body: dict[str, Any]
    match action:
        case Deal(_, order):
            type_, body = "deal", {"order": _cards(order)}
        case PlaceBid(_, bid):
            type_, body = "bid", {"bid": bid_out(bid).model_dump()}
        case Pass():
            type_, body = "pass", {}
        case Give(_, cards):
            type_, body = "give", {"cards": _cards(cards)}
        case Discard(_, cards):
            type_, body = "discard", {"cards": _cards(cards)}
        case Play(_, card):
            type_, body = "play", {"card": _card(card)}
    return cause(type_, origin=origin, seat=action.seat, body=body, request_id=request_id)


def _entry(name: str, by: Cause, data: dict[str, Any]) -> Entry:
    return Entry(secrets.token_hex(16), PREFIX + name, 1, by.data(), data)


def event_entry(event: Event, by: Cause) -> Entry:
    data: dict[str, Any]
    match event:
        case HandDealt(dealer, hands):
            name, data = "hand_dealt", {"dealer": dealer, "hands": [_cards(h) for h in hands]}
        case BidPlaced(seat, bid):
            name, data = "bid_placed", {"seat": seat, "bid": bid_out(bid).model_dump()}
        case Passed(seat):
            name, data = "passed", {"seat": seat}
        case BiddingClosed(declarer, won):
            data = {"declarer": declarer, "bid": None if won is None else bid_out(won).model_dump()}
            name = "bidding_closed"
        case CardsGiven(seat, cards):
            name, data = "cards_given", {"seat": seat, "cards": _cards(cards)}
        case Discarded(seat, cards):
            name, data = "discarded", {"seat": seat, "cards": _cards(cards)}
        case CardPlayed(seat, card):
            name, data = "card_played", {"seat": seat, "card": _card(card)}
        case TrickWon(seat, cards):
            name, data = "trick_won", {"seat": seat, "cards": _cards(cards)}
        case HandScored(deltas):
            name, data = "hand_scored", {"deltas": list(deltas)}
        case GameWon(team):
            name, data = "game_won", {"team": team}
    return _entry(name, by, data)


def config_data(config: TableConfig) -> dict[str, Any]:
    return {
        "seats": config.seats,
        "deck": [{"rank": int(rank), "copies": copies} for rank, copies in config.deck_spec],
        "swap_per_partner": config.swap_per_partner,
    }


def settings_data(settings: Settings) -> dict[str, Any]:
    return asdict(settings)


def table_opened(config: TableConfig, settings: Settings, first_dealer: int) -> Entry:
    return _entry(
        "table_opened",
        cause("open_table", origin="server", seat=None),
        {
            "config": config_data(config),
            "settings": settings_data(settings),
            "rules_version": RULES_VERSION,
            "first_dealer": first_dealer,
        },
    )


def seat_taken(seat: int) -> Entry:
    return _entry("seat_taken", cause("seat_join", origin="server", seat=seat), {"seat": seat})


def seat_left(seat: int, request_id: str | None) -> Entry:
    by = cause("leave", origin="server", seat=seat, request_id=request_id)
    return _entry("seat_left", by, {"seat": seat})
