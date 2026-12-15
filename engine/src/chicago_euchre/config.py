"""The table's shape and the rule settings, as data (ADR 0004)."""

from __future__ import annotations

from dataclasses import dataclass

from .cards import Card, Rank, Suit


@dataclass(frozen=True)
class TableConfig:
    """Everything that differs between a four-seat and a six-seat table."""

    seats: int
    # (rank, copies of that rank in each suit)
    deck_spec: tuple[tuple[Rank, int], ...]
    # Cards each sitting-out partner passes to an alone bidder.
    swap_per_partner: int

    def __post_init__(self) -> None:
        if self.seats < 2 or self.seats % 2:
            raise ValueError("seats must be an even number, two teams alternating")
        if self.deck_size % self.seats:
            raise ValueError("the whole deck must deal out evenly (no kitty)")

    @property
    def deck_size(self) -> int:
        return len(Suit) * sum(copies for _, copies in self.deck_spec)

    @property
    def hand_size(self) -> int:
        return self.deck_size // self.seats

    @property
    def teams(self) -> int:
        return 2

    def team_of(self, seat: int) -> int:
        return seat % self.teams

    def partners_of(self, seat: int) -> tuple[int, ...]:
        return tuple(
            s for s in range(self.seats) if s != seat and self.team_of(s) == self.team_of(seat)
        )

    def deck(self) -> tuple[Card, ...]:
        return tuple(
            sorted(
                Card(suit, rank)
                for suit in Suit
                for rank, copies in self.deck_spec
                for _ in range(copies)
            )
        )


@dataclass(frozen=True)
class Settings:
    """Rule points still to confirm with the family (docs/rules.md); values, not code shape."""

    winning_score: int = 40
    alone_value: int = 20
    # True: defenders score a point per trick on every hand. False: only when they bump.
    defenders_score_every_trick: bool = True
    # True: alone ranks above a bid of 10. False: alone ties 10, so only one can be bid.
    alone_outranks_ten: bool = True


_TOP = (Rank.TEN, 2), (Rank.JACK, 2), (Rank.QUEEN, 2), (Rank.KING, 2), (Rank.ACE, 2)

FOUR = TableConfig(seats=4, deck_spec=_TOP, swap_per_partner=3)
SIX = TableConfig(
    seats=6,
    deck_spec=((Rank.SEVEN, 1), (Rank.EIGHT, 2), (Rank.NINE, 2), *_TOP),
    swap_per_partner=2,
)
