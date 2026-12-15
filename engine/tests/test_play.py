import pytest

from chicago_euchre import (
    FOUR,
    Bid,
    IllegalAction,
    Pass,
    Phase,
    PlaceBid,
    Play,
    State,
    Suit,
    apply,
    legal_plays,
)

from .helpers import c, dealt

# Seat 2 will bid and lead. Hearts trump.
HANDS = [
    "JD 9H AC KC QC 10C 9C 8C 7C KS",     # seat 0: left bower, one heart
    "AS QS 10S 9S AD KD QD 10D 9D 8D",     # seat 1: spades
    "JH AH KH QH 10H 10C 10D 10S QC JC",   # seat 2: right bower
    "KS JS AC 7S 7D 8S 8H 7H 9C 9S",       # seat 3
]  # fmt: skip


def playing() -> State:
    state = dealt(FOUR, HANDS, dealer=0)
    state, _ = apply(state, Pass(1))
    state, _ = apply(state, PlaceBid(2, Bid(5, Suit.HEARTS)))
    for seat in (3, 0):
        state, _ = apply(state, Pass(seat))
    assert state.phase is Phase.PLAY and state.to_act == 2
    return state


def test_follow_suit_is_required_and_a_missing_suit_frees_the_hand() -> None:
    state, _ = apply(playing(), Play(2, c("10C")))
    # seat 3 holds clubs: must follow
    assert set(legal_plays(state, 3)) == {c("AC"), c("9C")}
    with pytest.raises(IllegalAction):
        apply(state, Play(3, c("7S")))


def test_the_left_bower_counts_as_trump_not_as_its_printed_suit() -> None:
    state, _ = apply(playing(), Play(2, c("QH")))  # a heart (trump) led
    # seat 3 holds 8H, 7H: must follow trump. Seat 0 holds 9H and JD (left bower): both are trump.
    state, _ = apply(state, Play(3, c("8H")))
    assert set(legal_plays(state, 0)) == {c("9H"), c("JD")}


def test_the_left_bower_need_not_follow_its_printed_suit() -> None:
    state = playing()
    state, _ = apply(state, Play(2, c("10D")))  # a diamond led
    state, _ = apply(state, Play(3, c("7D")))
    # seat 0's only diamond is JD, which is a heart now: it need not follow, so any card is legal
    assert set(legal_plays(state, 0)) == set(state.hands[0])


def test_only_the_seat_to_act_can_play_and_a_card_must_be_held() -> None:
    state = playing()
    with pytest.raises(IllegalAction):
        apply(state, Play(3, c("AC")))
    with pytest.raises(IllegalAction):
        apply(state, Play(2, c("AS")))


def test_the_trick_winner_leads_next_and_a_whole_trick_is_taken() -> None:
    state = playing()
    for seat, card in ((2, "QH"), (3, "8H"), (0, "9H"), (1, "9D")):
        state, _ = apply(state, Play(seat, c(card)))
    assert state.to_act == 2 and len(state.taken) == 1 and not state.trick
    assert state.tricks_won == (1, 0)  # seat 2 (team 0) took it with the queen of trump
