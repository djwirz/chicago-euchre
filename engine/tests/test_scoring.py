from chicago_euchre import FOUR, Bid, Settings, Suit
from chicago_euchre.scoring import game_winner, score_hand

S = Settings()
SIX = Bid(6, Suit.HEARTS)
ALONE = Bid(10, Suit.SPADES, alone=True)


def test_bid_six_take_eight_scores_six_and_the_others_two() -> None:
    assert score_hand(FOUR, S, SIX, 0, (8, 2)) == (6, 2)


def test_bid_made_exactly_scores_the_bid() -> None:
    assert score_hand(FOUR, S, SIX, 0, (6, 4)) == (6, 4)


def test_a_missed_bid_loses_the_bid_and_the_others_score_their_tricks() -> None:
    assert score_hand(FOUR, S, SIX, 0, (5, 5)) == (-6, 5)


def test_the_bidding_team_can_be_either_team() -> None:
    assert score_hand(FOUR, S, SIX, 1, (3, 7)) == (3, 6)


def test_alone_made_scores_twenty_and_missed_loses_twenty() -> None:
    assert score_hand(FOUR, S, ALONE, 0, (10, 0)) == (20, 0)
    assert score_hand(FOUR, S, ALONE, 0, (9, 1)) == (-20, 1)  # Dan: defenders score tricks


def test_setting_can_stop_defenders_scoring_on_a_made_bid() -> None:
    only_on_bump = Settings(defenders_score_every_trick=False)
    assert score_hand(FOUR, only_on_bump, SIX, 0, (8, 2)) == (6, 0)
    assert score_hand(FOUR, only_on_bump, SIX, 0, (5, 5)) == (-6, 5)


def test_setting_changes_the_alone_value() -> None:
    assert score_hand(FOUR, Settings(alone_value=30), ALONE, 0, (10, 0)) == (30, 0)


def test_reaching_forty_wins_only_by_making_your_own_bid() -> None:
    assert game_winner(FOUR, S, SIX, 0, (6, 4), (42, 10)) == 0
    assert game_winner(FOUR, S, SIX, 0, (6, 4), (30, 10)) is None


def test_reaching_forty_while_defending_a_made_bid_does_not_win() -> None:
    # team 1 sits on 41, but team 0 made its bid: play on
    assert game_winner(FOUR, S, SIX, 0, (6, 4), (30, 41)) is None


def test_bumping_the_other_team_wins_from_forty() -> None:
    assert game_winner(FOUR, S, SIX, 0, (4, 6), (10, 41)) == 1
    assert game_winner(FOUR, S, SIX, 0, (4, 6), (10, 39)) is None


def test_scores_can_go_below_zero() -> None:
    assert score_hand(FOUR, S, Bid(9, Suit.CLUBS), 0, (2, 8)) == (-9, 8)
