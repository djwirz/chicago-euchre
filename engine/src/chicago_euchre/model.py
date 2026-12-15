"""Bids, actions, events and the state a game folds into (ADR 0005)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from .cards import Card, Suit
from .config import Settings, TableConfig


class Phase(Enum):
    DEAL = "deal"  # waiting for the dealer's shuffled deck
    BID = "bid"
    GIVE = "give"  # alone: sitting-out partners pass cards to the bidder
    DISCARD = "discard"  # alone: the bidder, having seen the new cards, discards
    PLAY = "play"
    OVER = "over"


@dataclass(frozen=True)
class Bid:
    """A number of tricks and a trump suit (None is no-trump). Alone takes all the tricks."""

    tricks: int
    trump: Suit | None
    alone: bool = False


# --- actions: what a seat asks to do -------------------------------------------------


@dataclass(frozen=True)
class Deal:
    seat: int
    order: tuple[Card, ...]  # the whole deck, shuffled by the caller


@dataclass(frozen=True)
class PlaceBid:
    seat: int
    bid: Bid


@dataclass(frozen=True)
class Pass:
    seat: int


@dataclass(frozen=True)
class Give:
    seat: int
    cards: tuple[Card, ...]


@dataclass(frozen=True)
class Discard:
    seat: int
    cards: tuple[Card, ...]


@dataclass(frozen=True)
class Play:
    seat: int
    card: Card


Action = Deal | PlaceBid | Pass | Give | Discard | Play

# --- events: what happened. The log holds every hand, so it is never sent to a player ---


@dataclass(frozen=True)
class HandDealt:
    dealer: int
    hands: tuple[tuple[Card, ...], ...]


@dataclass(frozen=True)
class BidPlaced:
    seat: int
    bid: Bid


@dataclass(frozen=True)
class Passed:
    seat: int


@dataclass(frozen=True)
class BiddingClosed:
    declarer: int | None  # None: everyone passed, cards thrown in
    bid: Bid | None


@dataclass(frozen=True)
class CardsGiven:
    seat: int
    cards: tuple[Card, ...]


@dataclass(frozen=True)
class Discarded:
    seat: int
    cards: tuple[Card, ...]


@dataclass(frozen=True)
class CardPlayed:
    seat: int
    card: Card


@dataclass(frozen=True)
class TrickWon:
    seat: int
    cards: tuple[Card, ...]


@dataclass(frozen=True)
class HandScored:
    deltas: tuple[int, ...]  # score change per team


@dataclass(frozen=True)
class GameWon:
    team: int


Event = (
    HandDealt
    | BidPlaced
    | Passed
    | BiddingClosed
    | CardsGiven
    | Discarded
    | CardPlayed
    | TrickWon
    | HandScored
    | GameWon
)


@dataclass(frozen=True)
class State:
    config: TableConfig
    settings: Settings
    phase: Phase
    scores: tuple[int, ...]
    dealer: int
    hands: tuple[tuple[Card, ...], ...]
    set_aside: tuple[Card, ...] = ()
    to_act: int | None = None
    bids_taken: int = 0
    high_bid: Bid | None = None
    high_bidder: int | None = None
    contract: Bid | None = None
    declarer: int | None = None
    sitting_out: frozenset[int] = field(default_factory=frozenset)
    given: frozenset[int] = field(default_factory=frozenset)
    trick: tuple[tuple[int, Card], ...] = ()
    taken: tuple[tuple[Card, ...], ...] = ()
    tricks_won: tuple[int, ...] = ()  # per team, this hand
    winner: int | None = None  # winning team


class IllegalAction(ValueError):
    """The action is not allowed in this state."""
