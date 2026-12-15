"""Cards, suits and the card order (docs/rules.md, "Card order")."""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum


class Suit(IntEnum):
    CLUBS = 0
    DIAMONDS = 1
    HEARTS = 2
    SPADES = 3


class Rank(IntEnum):
    SEVEN = 7
    EIGHT = 8
    NINE = 9
    TEN = 10
    JACK = 11
    QUEEN = 12
    KING = 13
    ACE = 14


@dataclass(frozen=True, order=True)
class Card:
    suit: Suit
    rank: Rank

    def __str__(self) -> str:
        return f"{self.rank.name[0] if self.rank != Rank.TEN else '10'}{'CDHS'[self.suit]}"


def same_colour_suit(suit: Suit) -> Suit:
    """The other suit of the same colour (clubs/spades, diamonds/hearts)."""
    return Suit(3 - suit)


def is_right_bower(card: Card, trump: Suit | None) -> bool:
    return trump is not None and card.rank == Rank.JACK and card.suit == trump


def is_left_bower(card: Card, trump: Suit | None) -> bool:
    return trump is not None and card.rank == Rank.JACK and card.suit == same_colour_suit(trump)


def effective_suit(card: Card, trump: Suit | None) -> Suit:
    """The suit a card counts as: the left bower is a trump."""
    return trump if is_left_bower(card, trump) and trump is not None else card.suit


def strength(card: Card, trump: Suit | None, led: Suit) -> int:
    """How well a card does in a trick whose led suit (as effective suit) is `led`.

    Higher wins. Cards that are neither trump nor the led suit score 0.
    """
    if is_right_bower(card, trump):
        return 1000
    if is_left_bower(card, trump):
        return 900
    if trump is not None and card.suit == trump:
        return 500 + card.rank
    return int(card.rank) if card.suit == led else 0


def trick_winner(plays: tuple[tuple[int, Card], ...], trump: Suit | None) -> int:
    """The seat that wins a trick. Identical cards: the first one played wins."""
    led = effective_suit(plays[0][1], trump)
    best_seat, best_card = plays[0]
    best = strength(best_card, trump, led)
    for seat, card in plays[1:]:
        s = strength(card, trump, led)
        if s > best:
            best_seat, best = seat, s
    return best_seat
