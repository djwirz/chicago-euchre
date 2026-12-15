import random
from collections import Counter

import pytest

from chicago_euchre import FOUR, SIX, Rank, Suit, TableConfig, apply, new_game, shuffled_deck
from chicago_euchre.model import Deal


def test_four_seat_deck_is_forty_cards_ten_each() -> None:
    deck = FOUR.deck()
    assert len(deck) == 40 and FOUR.hand_size == 10
    counts = Counter(deck)
    assert set(counts.values()) == {2}
    assert {card.rank for card in deck} == {Rank.TEN, Rank.JACK, Rank.QUEEN, Rank.KING, Rank.ACE}


def test_six_seat_deck_is_sixty_cards_ten_each() -> None:
    deck = SIX.deck()
    assert len(deck) == 60 and SIX.hand_size == 10
    counts = Counter(deck)
    for suit in Suit:
        for rank in Rank:
            expected = 1 if rank == Rank.SEVEN else 2
            assert counts[next(c for c in counts if c.suit == suit and c.rank == rank)] == expected


def test_teams_alternate_and_partners_are_the_rest_of_the_team() -> None:
    assert [FOUR.team_of(s) for s in range(4)] == [0, 1, 0, 1]
    assert FOUR.partners_of(0) == (2,)
    assert SIX.partners_of(1) == (3, 5)


def test_six_seat_deal_uses_the_whole_deck_with_no_kitty() -> None:
    rng = random.Random(1)
    state = new_game(SIX)
    state, _ = apply(state, Deal(0, shuffled_deck(SIX, rng)))
    assert [len(h) for h in state.hands] == [10] * 6
    assert Counter(c for h in state.hands for c in h) == Counter(SIX.deck())


def test_a_deck_that_does_not_deal_evenly_is_refused() -> None:
    with pytest.raises(ValueError):
        TableConfig(seats=6, deck_spec=((Rank.ACE, 1),), swap_per_partner=2)
