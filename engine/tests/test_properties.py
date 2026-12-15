"""Property tests: random legal play of whole games keeps every invariant."""

import random
from collections import Counter
from dataclasses import replace

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from chicago_euchre import (
    FOUR,
    SIX,
    Action,
    Event,
    IllegalAction,
    Phase,
    Play,
    Settings,
    State,
    TableConfig,
    all_cards,
    apply,
    fold,
    legal_actions,
    legal_plays,
    new_game,
)
from chicago_euchre.model import HandScored

from .helpers import play_game, random_action

configs = st.sampled_from([FOUR, SIX])
seeds = st.integers(min_value=0, max_value=2**32 - 1)
rules = st.builds(
    Settings,
    winning_score=st.sampled_from([5, 10, 40]),
    alone_value=st.sampled_from([20, 30]),
    defenders_score_every_trick=st.booleans(),
    alone_outranks_ten=st.booleans(),
)


def check_step(state: State, action: Action, events: list[Event]) -> None:
    cfg = state.config
    # Cards add up: every card is in exactly one place.
    assert all_cards(state) == Counter(cfg.deck())
    # Only seats that are in the hand hold cards, and never more than a full hand + swap.
    for seat, hand in enumerate(state.hands):
        assert len(hand) <= cfg.hand_size + cfg.swap_per_partner * len(cfg.partners_of(seat))
        if seat in state.sitting_out and state.phase is not Phase.GIVE:
            assert hand == ()
    # Whoever may act has at least one legal move (or the caller must deal).
    if state.phase is Phase.PLAY:
        assert state.to_act is not None and legal_actions(state, state.to_act)
    # Hand-end scoring is zero-sum-free but bounded: nobody scores more than a hand allows.
    for event in events:
        if isinstance(event, HandScored):
            assert all(
                abs(d) <= max(state.settings.alone_value, cfg.hand_size) for d in event.deltas
            )


@given(configs, rules, seeds)
@settings(max_examples=60, deadline=None)
def test_random_legal_games_keep_every_invariant(
    config: TableConfig, rules: Settings, seed: int
) -> None:
    final, log = play_game(config, rules, random.Random(seed), on_step=check_step)
    # The event log alone rebuilds the game (ADR 0005).
    assert fold(new_game(config, rules), log) == final
    if final.phase is Phase.OVER:
        assert final.winner is not None and final.scores[final.winner] >= rules.winning_score


@given(configs, seeds, st.data())
@settings(max_examples=40, deadline=None)
def test_only_legal_moves_are_accepted(config: TableConfig, seed: int, data: st.DataObject) -> None:
    """Whatever a seat tries, an illegal action is refused."""
    rng = random.Random(seed)
    state = new_game(config)
    for _ in range(data.draw(st.integers(0, 200))):
        if state.phase is Phase.OVER:
            return
        state, _ = apply(state, random_action(state, rng))
    if state.phase in (Phase.DEAL, Phase.OVER):
        return
    actor = state.to_act
    if actor is None:  # a swap: the partners act
        actor = sorted(state.sitting_out - state.given)[0]
    acts = legal_actions(state, actor)
    assert acts
    # The same action from a seat that may not act is refused (only the seat to act can act).
    for seat in range(config.seats):
        if seat != actor and not legal_actions(state, seat):
            moved = replace(acts[0], seat=seat)
            with pytest.raises(IllegalAction):
                apply(state, moved)
    if state.phase is Phase.PLAY:  # follow suit: a held card that is not legal is refused
        legal = set(legal_plays(state, actor))
        for card in set(state.hands[actor]) - legal:
            with pytest.raises(IllegalAction):
                apply(state, Play(actor, card))
        assert legal


@given(configs, seeds)
@settings(max_examples=30, deadline=None)
def test_every_listed_legal_action_is_accepted(config: TableConfig, seed: int) -> None:
    rng = random.Random(seed)
    state = new_game(config)
    for _ in range(400):
        if state.phase is Phase.OVER:
            break
        action = random_action(state, rng)
        if state.phase is not Phase.DEAL and state.to_act is not None:
            for listed in legal_actions(state, state.to_act)[:20]:
                apply(state, listed)  # must not raise
        state, _ = apply(state, action)
