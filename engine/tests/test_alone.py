import random

import pytest

from chicago_euchre import (
    FOUR,
    SIX,
    Bid,
    Discard,
    Give,
    IllegalAction,
    Pass,
    Phase,
    PlaceBid,
    Play,
    State,
    Suit,
    TableConfig,
    all_cards,
    apply,
    legal_actions,
)

from .helpers import dealt_random

ALONE = Bid(10, Suit.HEARTS, alone=True)


def bid_alone(config: TableConfig, bidder: int, seed: int = 3) -> State:
    state = dealt_random(config, random.Random(seed))
    while state.to_act != bidder:
        state, _ = apply(state, Pass(state.to_act))  # type: ignore[arg-type]
    state, _ = apply(state, PlaceBid(bidder, ALONE))
    while state.phase is Phase.BID:
        state, _ = apply(state, Pass(state.to_act))  # type: ignore[arg-type]
    return state


def test_four_seat_partner_passes_three_then_the_bidder_sees_them_and_discards_three() -> None:
    state = bid_alone(FOUR, bidder=2)
    assert state.phase is Phase.GIVE and state.sitting_out == frozenset({0})
    with pytest.raises(IllegalAction):  # the bidder cannot give; the partner must
        apply(state, Give(2, state.hands[2][:3]))
    with pytest.raises(IllegalAction):  # the right number
        apply(state, Give(0, state.hands[0][:2]))
    gift = state.hands[0][:3]
    state, _ = apply(state, Give(0, gift))
    assert state.phase is Phase.DISCARD and state.to_act == 2
    assert len(state.hands[2]) == 13 and all(card in state.hands[2] for card in gift)
    assert state.hands[0] == ()  # the partner's other seven cards are set aside
    assert len(state.set_aside) == 7
    with pytest.raises(IllegalAction):  # three, not two
        apply(state, Discard(2, state.hands[2][:2]))
    state, _ = apply(state, Discard(2, state.hands[2][:3]))
    assert state.phase is Phase.PLAY and state.to_act == 2
    assert len(state.hands[2]) == 10 and len(state.set_aside) == 10


def test_bidder_may_discard_a_card_that_just_arrived() -> None:
    state = bid_alone(FOUR, bidder=2)
    gift = state.hands[0][:3]
    state, _ = apply(state, Give(0, gift))
    state, _ = apply(state, Discard(2, gift))
    assert len(state.hands[2]) == 10


def test_six_seat_each_partner_passes_two_and_the_bidder_discards_four() -> None:
    state = bid_alone(SIX, bidder=1)
    assert state.sitting_out == frozenset({3, 5})
    state, _ = apply(state, Give(3, state.hands[3][:2]))
    assert state.phase is Phase.GIVE and state.to_act is None
    with pytest.raises(IllegalAction):  # a partner gives once
        apply(state, Give(3, state.hands[1][:2]))
    state, _ = apply(state, Give(5, state.hands[5][:2]))
    assert state.phase is Phase.DISCARD and len(state.hands[1]) == 14
    state, _ = apply(state, Discard(1, state.hands[1][:4]))
    assert len(state.hands[1]) == 10 and state.phase is Phase.PLAY


def test_cards_add_up_through_the_swap() -> None:
    state = bid_alone(SIX, bidder=1)
    deck = SIX.deck()
    assert sorted(all_cards(state).elements()) == sorted(deck)
    state, _ = apply(state, Give(3, state.hands[3][:2]))
    state, _ = apply(state, Give(5, state.hands[5][:2]))
    state, _ = apply(state, Discard(1, state.hands[1][:4]))
    assert sorted(all_cards(state).elements()) == sorted(deck)


def test_four_seat_alone_trick_has_three_cards_and_skips_the_partner() -> None:
    state = bid_alone(FOUR, bidder=2)
    state, _ = apply(state, Give(0, state.hands[0][:3]))
    state, _ = apply(state, Discard(2, state.hands[2][:3]))
    order = []
    for _ in range(3):
        seat = state.to_act
        assert seat is not None and seat != 0
        order.append(seat)
        state, _ = apply(state, legal_actions(state, seat)[0])
    assert order[0] == 2 and sorted(order) == [1, 2, 3]
    assert len(state.taken) == 1 and len(state.taken[0]) == 3


def test_a_sitting_out_partner_cannot_play_or_bid() -> None:
    state = bid_alone(FOUR, bidder=2)
    state, _ = apply(state, Give(0, state.hands[0][:3]))
    state, _ = apply(state, Discard(2, state.hands[2][:3]))
    assert legal_actions(state, 0) == []
    with pytest.raises(IllegalAction):
        apply(state, Play(0, state.set_aside[0]))
