from chicago_euchre import Suit
from chicago_euchre.cards import effective_suit, same_colour_suit, strength, trick_winner

from .helpers import c


def winner(trump: Suit | None, *plays: str) -> int:
    return trick_winner(tuple((i, c(p)) for i, p in enumerate(plays)), trump)


def test_left_bower_is_the_other_jack_of_the_same_colour() -> None:
    assert same_colour_suit(Suit.HEARTS) == Suit.DIAMONDS
    assert same_colour_suit(Suit.CLUBS) == Suit.SPADES
    assert effective_suit(c("JD"), Suit.HEARTS) == Suit.HEARTS
    assert effective_suit(c("JH"), Suit.HEARTS) == Suit.HEARTS
    assert effective_suit(c("JS"), Suit.HEARTS) == Suit.SPADES


def test_trump_order_right_left_ace_king_queen_ten() -> None:
    order = ["JH", "JD", "AH", "KH", "QH", "10H"]
    scores = [strength(c(x), Suit.HEARTS, Suit.HEARTS) for x in order]
    assert scores == sorted(scores, reverse=True)
    assert len(set(scores)) == len(order)


def test_six_seat_low_trumps_follow_ten() -> None:
    assert strength(c("10H"), Suit.HEARTS, Suit.HEARTS) > strength(
        c("9H"), Suit.HEARTS, Suit.HEARTS
    )
    assert strength(c("9H"), Suit.HEARTS, Suit.HEARTS) > strength(c("7H"), Suit.HEARTS, Suit.HEARTS)


def test_other_suits_run_ace_down_with_jack_above_ten() -> None:
    assert winner(Suit.HEARTS, "10S", "JS", "KS", "QS") == 2
    assert winner(Suit.HEARTS, "10S", "JS", "QS") == 2


def test_any_trump_beats_the_led_suit() -> None:
    assert winner(Suit.HEARTS, "AS", "9H") == 1
    assert winner(Suit.HEARTS, "AS", "KS", "7H", "AD") == 2


def test_off_suit_non_trump_never_wins() -> None:
    assert winner(Suit.HEARTS, "10S", "AC", "AD") == 0


def test_left_bower_loses_only_to_right_bower() -> None:
    assert winner(Suit.HEARTS, "JD", "AH") == 0
    assert winner(Suit.HEARTS, "JD", "JH") == 1


def test_left_bower_led_counts_as_a_trump_lead() -> None:
    # Hearts trump: the jack of diamonds led is a trump, so a diamond follows it and
    # an off-suit ace cannot win.
    assert winner(Suit.HEARTS, "JD", "AS", "AD") == 0
    assert winner(Suit.HEARTS, "JD", "AS", "JH") == 2


def test_the_suit_that_lent_the_left_bower_has_no_jack() -> None:
    # Diamonds led, hearts trump: the jack of diamonds is a trump, not a diamond.
    assert winner(Suit.HEARTS, "KD", "JD", "AD") == 1


def test_no_trump_has_no_bowers() -> None:
    assert winner(None, "AH", "JH", "JD") == 0
    assert winner(None, "10H", "JH") == 1


def test_identical_cards_first_played_wins() -> None:
    assert winner(Suit.CLUBS, "AH", "AH") == 0
    assert winner(None, "9S", "9S", "10S") == 2
