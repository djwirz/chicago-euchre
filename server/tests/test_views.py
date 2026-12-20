"""Hidden hands (invariant 1): a seat's view must not depend on anyone else's cards."""

import random
from dataclasses import replace

from chicago_euchre import Card, Phase, State
from hypothesis import given, settings
from hypothesis import strategies as st

from chicago_euchre_server.views import Occupant, PublicLog, view_for

from .helpers import random_state

OCCUPANTS: list[Occupant | None] = [Occupant(f"p{i}", True) for i in range(4)]


def view(state: State | None, seat: int, log: PublicLog | None = None) -> str:
    v = view_for(
        state,
        seat,
        occupants=OCCUPANTS,
        log=log or PublicLog(),
        move=7,
        token="t",
        table="T" * 22,
        ref="ref",
    )
    return v.model_dump_json()


def scramble(state: State, seat: int, rng: random.Random) -> State:
    """The same table, except that every card nobody has played face up is replaced by another."""
    deck = list(state.config.deck())

    def fresh(count: int) -> tuple[Card, ...]:
        return tuple(rng.choice(deck) for _ in range(count))

    hands = tuple(h if s == seat else fresh(len(h)) for s, h in enumerate(state.hands))
    return replace(
        state,
        hands=hands,
        set_aside=fresh(len(state.set_aside)),
        taken=tuple(fresh(len(t)) for t in state.taken),
    )


@given(st.integers(0, 2**32 - 1), st.integers(1, 120))
@settings(max_examples=150, deadline=None)
def test_a_view_does_not_depend_on_other_seats_hands_or_discards(seed: int, steps: int) -> None:
    rng = random.Random(seed)
    state = random_state(rng, steps)
    if state.phase is Phase.DEAL:
        return
    for seat in range(4):
        assert view(state, seat) == view(scramble(state, seat, rng), seat)


@given(st.integers(0, 2**32 - 1), st.integers(1, 120))
@settings(max_examples=60, deadline=None)
def test_a_view_does_depend_on_your_own_hand(seed: int, steps: int) -> None:
    """The check above would pass for a view that shows nothing; this one would not."""
    rng = random.Random(seed)
    state = random_state(rng, steps)
    if state.phase is Phase.DEAL or not state.hands[0]:
        return
    other = replace(state, hands=((*state.hands[0][1:], state.hands[0][0]), *state.hands[1:]))
    changed = replace(state, hands=(state.hands[0][1:], *state.hands[1:]))
    assert view(state, 0) != view(changed, 0)
    assert view(state, 0) == view(other, 0)  # order of your own cards does not matter


@given(st.integers(0, 2**32 - 1), st.integers(1, 120))
@settings(max_examples=100, deadline=None)
def test_a_view_shows_only_your_cards_and_face_up_cards(seed: int, steps: int) -> None:
    rng = random.Random(seed)
    state = random_state(rng, steps)
    if state.phase is Phase.DEAL:
        return
    for seat in range(4):
        v = view_for(
            state,
            seat,
            occupants=OCCUPANTS,
            log=PublicLog(),
            move=0,
            token="t",
            table="T" * 22,
            ref="r",
        )
        mine = sorted((c.rank, c.suit) for c in v.hand)
        assert len(v.hand) == len(state.hands[seat])
        assert all(p.cards == len(state.hands[p.seat]) for p in v.players)
        played = [(p.card.rank, p.card.suit) for p in v.trick]
        assert sorted(played) == sorted((int(c.rank), "CDHS"[c.suit]) for _, c in state.trick)
        legal_cards = [(x.card.rank, x.card.suit) for x in v.legal if x.card]
        assert all(c in mine for c in legal_cards)  # you are only offered cards you hold


def test_before_the_game_starts_a_view_holds_no_cards() -> None:
    v = view_for(
        None,
        0,
        occupants=[Occupant("a", True), None, None, None],
        log=PublicLog(),
        move=0,
        token="t",
        table="T" * 22,
        ref="r",
    )
    assert v.phase == "waiting" and v.hand == [] and v.legal == []
