"""Shared test helpers: building states and driving games with random legal moves."""

from __future__ import annotations

import random
from collections.abc import Callable

from chicago_euchre import (
    Card,
    Deal,
    Event,
    Give,
    Pass,
    Phase,
    PlaceBid,
    Rank,
    Settings,
    State,
    Suit,
    TableConfig,
    apply,
    legal_actions,
    new_game,
    reduce,
    shuffled_deck,
)
from chicago_euchre.model import Action, HandDealt


def c(text: str) -> Card:
    """c('JH') is the jack of hearts; c('10S') the ten of spades."""
    ranks = {"7": Rank.SEVEN, "8": Rank.EIGHT, "9": Rank.NINE, "10": Rank.TEN, "J": Rank.JACK,
             "Q": Rank.QUEEN, "K": Rank.KING, "A": Rank.ACE}  # fmt: skip
    suits = {"C": Suit.CLUBS, "D": Suit.DIAMONDS, "H": Suit.HEARTS, "S": Suit.SPADES}
    return Card(suits[text[-1]], ranks[text[:-1]])


def hand(text: str) -> tuple[Card, ...]:
    return tuple(c(t) for t in text.split())


def dealt(config: TableConfig, hands: list[str], settings: Settings | None = None,
          dealer: int = 0) -> State:  # fmt: skip
    """A state in the bidding phase with the given hands (not necessarily a legal deck)."""
    state = new_game(config, settings, first_dealer=dealer)
    return reduce(state, HandDealt(dealer, tuple(hand(h) for h in hands)))


def dealt_random(
    config: TableConfig, rng: random.Random, settings: Settings | None = None
) -> State:
    state = new_game(config, settings)
    state, _ = apply(state, Deal(state.dealer, shuffled_deck(config, rng)))
    return state


def random_action(state: State, rng: random.Random) -> Action:
    """A random legal action for whoever has to act. Bids are rare so hands get played."""
    if state.phase is Phase.DEAL:
        return Deal(state.dealer, shuffled_deck(state.config, rng))
    if state.phase is Phase.GIVE:
        seats = sorted(state.sitting_out - state.given)
        seat = rng.choice(seats)
    else:
        assert state.to_act is not None
        seat = state.to_act
    actions = legal_actions(state, seat)
    if state.phase is Phase.BID:
        passes = [a for a in actions if isinstance(a, Pass)]
        bids = [a for a in actions if isinstance(a, PlaceBid)]
        if bids and rng.random() < 0.3:
            alone = [a for a in bids if a.bid.alone]
            return rng.choice(alone if alone and rng.random() < 0.3 else bids)
        return passes[0]
    return rng.choice(actions)


def play_game(
    config: TableConfig,
    settings: Settings,
    rng: random.Random,
    max_hands: int = 40,
    on_step: Callable[[State, Action, list[Event]], None] | None = None,
) -> tuple[State, list[Event]]:
    """Play random legal moves until the game ends or max_hands hands have been dealt."""
    state = new_game(config, settings)
    log: list[Event] = []
    hands_dealt = 0
    while state.phase is not Phase.OVER:
        action = random_action(state, rng)
        if isinstance(action, Deal):
            hands_dealt += 1
            if hands_dealt > max_hands:
                break
        state, events = apply(state, action)
        log.extend(events)
        if on_step:
            on_step(state, action, events)
    return state, log


def give_all(state: State, rng: random.Random) -> State:
    """Have every sitting-out partner pass random cards."""
    while state.phase is Phase.GIVE:
        seat = sorted(state.sitting_out - state.given)[0]
        action = rng.choice([a for a in legal_actions(state, seat) if isinstance(a, Give)])
        state, _ = apply(state, action)
    return state
