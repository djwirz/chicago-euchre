import pytest

from chicago_euchre import (
    FOUR,
    Bid,
    IllegalAction,
    Pass,
    Phase,
    PlaceBid,
    Settings,
    State,
    Suit,
    apply,
    legal_actions,
)

from .helpers import dealt

HANDS = ["AH KH QH JH 10H AS KS QS JS 10S"] * 4


def start(settings: Settings | None = None) -> State:
    return dealt(FOUR, HANDS, settings)  # dealer is seat 0, so seat 1 bids first


def test_bidding_starts_left_of_the_dealer_and_each_seat_gets_one_turn() -> None:
    state = start()
    assert state.phase is Phase.BID and state.to_act == 1
    for seat in (1, 2, 3, 0):
        assert state.to_act == seat
        state, _ = apply(state, Pass(seat))
    assert state.phase is Phase.DEAL  # all passed


def test_only_the_seat_to_act_may_bid() -> None:
    with pytest.raises(IllegalAction):
        apply(start(), PlaceBid(2, Bid(1, Suit.HEARTS)))
    with pytest.raises(IllegalAction):
        apply(start(), Pass(0))


def test_a_bid_must_be_a_higher_number_and_a_new_suit_at_the_same_number_does_not_count() -> None:
    state, _ = apply(start(), PlaceBid(1, Bid(4, Suit.HEARTS)))
    for bad in (Bid(4, Suit.SPADES), Bid(4, None), Bid(3, Suit.CLUBS)):
        with pytest.raises(IllegalAction):
            apply(state, PlaceBid(2, bad))
    state, _ = apply(state, PlaceBid(2, Bid(5, Suit.SPADES)))
    assert state.high_bid == Bid(5, Suit.SPADES) and state.high_bidder == 2


def test_the_dealer_must_raise_like_anyone_else() -> None:
    state = start()
    state, _ = apply(state, PlaceBid(1, Bid(6, Suit.HEARTS)))
    state, _ = apply(state, Pass(2))
    state, _ = apply(state, Pass(3))
    assert state.to_act == 0
    with pytest.raises(IllegalAction):
        apply(state, PlaceBid(0, Bid(6, Suit.CLUBS)))
    state, _ = apply(state, PlaceBid(0, Bid(7, Suit.CLUBS)))
    assert state.phase is Phase.PLAY and state.declarer == 0


def test_bids_outside_one_to_ten_are_refused() -> None:
    for bad in (Bid(0, None), Bid(11, None), Bid(6, None, alone=True)):
        with pytest.raises(IllegalAction):
            apply(start(), PlaceBid(1, bad))


def test_alone_ranks_above_ten_and_ten_is_played_with_partners() -> None:
    state, _ = apply(start(), PlaceBid(1, Bid(10, Suit.HEARTS)))
    assert PlaceBid(2, Bid(10, Suit.CLUBS, alone=True)) in legal_actions(state, 2)
    state, _ = apply(state, PlaceBid(2, Bid(10, Suit.CLUBS, alone=True)))
    assert not [a for a in legal_actions(state, 3) if isinstance(a, PlaceBid)]
    state, _ = apply(state, Pass(3))
    state, _ = apply(state, Pass(0))
    assert state.sitting_out == frozenset({0}) and state.phase is Phase.GIVE
    played_ten = apply(start(), PlaceBid(1, Bid(10, Suit.HEARTS)))[0]
    for seat in (2, 3, 0):
        played_ten = apply(played_ten, Pass(seat))[0]
    assert played_ten.sitting_out == frozenset() and played_ten.phase is Phase.PLAY


def test_setting_can_make_alone_tie_ten() -> None:
    state, _ = apply(start(Settings(alone_outranks_ten=False)), PlaceBid(1, Bid(10, None)))
    assert not [a for a in legal_actions(state, 2) if isinstance(a, PlaceBid)]


def test_everyone_passing_throws_the_cards_in_and_the_next_player_deals() -> None:
    state = start()
    for seat in (1, 2, 3, 0):
        state, _ = apply(state, Pass(seat))
    assert state.phase is Phase.DEAL and state.dealer == 1 and state.contract is None


def test_the_winning_bidder_leads_the_first_trick() -> None:
    state = start()
    state, _ = apply(state, Pass(1))
    state, _ = apply(state, PlaceBid(2, Bid(3, None)))
    state, _ = apply(state, Pass(3))
    state, _ = apply(state, Pass(0))
    assert state.phase is Phase.PLAY and state.to_act == 2
