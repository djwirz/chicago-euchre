"""The rules engine: decide what an action does, fold events into state, list legal actions.

Pure functions only. No network, storage or clock. The caller supplies the shuffled deck.
"""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Iterable
from dataclasses import replace
from itertools import combinations

from .cards import Card, Suit, effective_suit, trick_winner
from .config import Settings, TableConfig
from .model import (
    Action,
    Bid,
    BiddingClosed,
    BidPlaced,
    CardPlayed,
    CardsGiven,
    Deal,
    Discard,
    Discarded,
    Event,
    GameWon,
    Give,
    HandDealt,
    HandScored,
    IllegalAction,
    Pass,
    Passed,
    Phase,
    PlaceBid,
    Play,
    State,
    TrickWon,
)
from .scoring import bid_level, game_winner, score_hand


def new_game(config: TableConfig, settings: Settings | None = None, first_dealer: int = 0) -> State:
    return State(
        config=config,
        settings=settings or Settings(),
        phase=Phase.DEAL,
        scores=(0,) * config.teams,
        dealer=first_dealer,
        hands=((),) * config.seats,
        to_act=first_dealer,
        tricks_won=(0,) * config.teams,
    )


def shuffled_deck(config: TableConfig, rng: random.Random) -> tuple[Card, ...]:
    """A shuffled deck. The server passes a secure source; tests pass a seeded one."""
    deck = list(config.deck())
    rng.shuffle(deck)
    return tuple(deck)


def hand_of(state: State, seat: int) -> tuple[Card, ...]:
    return state.hands[seat]


def all_cards(state: State) -> Counter[Card]:
    """Every card, wherever it is: hands, current trick, taken tricks, set aside."""
    cards: Counter[Card] = Counter()
    for hand in state.hands:
        cards.update(hand)
    cards.update(state.set_aside)
    cards.update(card for _, card in state.trick)
    for trick in state.taken:
        cards.update(trick)
    return cards


# --- state changes -------------------------------------------------------------------


def _next_active(state: State, seat: int) -> int:
    n = state.config.seats
    seat = (seat + 1) % n
    while seat in state.sitting_out:
        seat = (seat + 1) % n
    return seat


def _remove(hand: tuple[Card, ...], cards: Iterable[Card]) -> tuple[Card, ...]:
    rest = list(hand)
    for card in cards:
        rest.remove(card)
    return tuple(rest)


def _set_hand(state: State, seat: int, hand: tuple[Card, ...]) -> tuple[tuple[Card, ...], ...]:
    return tuple(hand if s == seat else h for s, h in enumerate(state.hands))


def reduce(state: State, event: Event) -> State:
    """Apply one event. This is the only place state changes."""
    n = state.config.seats
    match event:
        case HandDealt(dealer, hands):
            return replace(
                state,
                phase=Phase.BID,
                dealer=dealer,
                hands=hands,
                set_aside=(),
                to_act=(dealer + 1) % n,
                bids_taken=0,
                high_bid=None,
                high_bidder=None,
                contract=None,
                declarer=None,
                sitting_out=frozenset(),
                given=frozenset(),
                trick=(),
                taken=(),
                tricks_won=(0,) * state.config.teams,
            )
        case BidPlaced(seat, bid):
            return replace(
                state,
                high_bid=bid,
                high_bidder=seat,
                bids_taken=state.bids_taken + 1,
                to_act=(seat + 1) % n,
            )
        case Passed(seat):
            return replace(state, bids_taken=state.bids_taken + 1, to_act=(seat + 1) % n)
        case BiddingClosed(None, _):
            return replace(state, phase=Phase.DEAL, dealer=(state.dealer + 1) % n, to_act=None)
        case BiddingClosed(declarer, bid) if declarer is not None and bid is not None:
            out = frozenset(state.config.partners_of(declarer)) if bid.alone else frozenset()
            return replace(
                state,
                contract=bid,
                declarer=declarer,
                sitting_out=out,
                phase=Phase.GIVE if bid.alone else Phase.PLAY,
                to_act=None if bid.alone else declarer,
            )
        case CardsGiven(seat, cards):
            assert state.declarer is not None
            given = state.given | {seat}
            kept_back = _remove(state.hands[seat], cards)
            hands = tuple(
                (*h, *cards) if s == state.declarer else (() if s == seat else h)
                for s, h in enumerate(state.hands)
            )
            done = given == state.sitting_out
            return replace(
                state,
                hands=hands,
                set_aside=(*state.set_aside, *kept_back),
                given=given,
                phase=Phase.DISCARD if done else Phase.GIVE,
                to_act=state.declarer if done else None,
            )
        case Discarded(seat, cards):
            return replace(
                state,
                hands=_set_hand(state, seat, _remove(state.hands[seat], cards)),
                set_aside=(*state.set_aside, *cards),
                phase=Phase.PLAY,
                to_act=seat,
            )
        case CardPlayed(seat, card):
            trick = (*state.trick, (seat, card))
            complete = len(trick) == n - len(state.sitting_out)
            return replace(
                state,
                hands=_set_hand(state, seat, _remove(state.hands[seat], [card])),
                trick=trick,
                to_act=None if complete else _next_active(state, seat),
            )
        case TrickWon(seat, cards):
            team = state.config.team_of(seat)
            won = tuple(w + (t == team) for t, w in enumerate(state.tricks_won))
            return replace(
                state, taken=(*state.taken, cards), trick=(), tricks_won=won, to_act=seat
            )
        case HandScored(deltas):
            return replace(
                state,
                scores=tuple(s + d for s, d in zip(state.scores, deltas, strict=True)),
                phase=Phase.DEAL,
                dealer=(state.dealer + 1) % n,
                to_act=None,
            )
        case GameWon(team):
            return replace(state, phase=Phase.OVER, winner=team, to_act=None)
    raise AssertionError(f"unhandled event {event!r}")  # pragma: no cover


def fold(state: State, events: Iterable[Event]) -> State:
    for event in events:
        state = reduce(state, event)
    return state


# --- legality ------------------------------------------------------------------------


def _all_bids(state: State) -> list[Bid]:
    hand = state.config.hand_size
    trumps: list[Suit | None] = [*Suit, None]
    bids = [Bid(t, trump) for t in range(1, hand + 1) for trump in trumps]
    bids += [Bid(hand, trump, alone=True) for trump in trumps]
    return bids


def _bid_ok(state: State, bid: Bid) -> bool:
    hand = state.config.hand_size
    if not 1 <= bid.tricks <= hand or (bid.alone and bid.tricks != hand):
        return False
    level = bid_level(bid, state.config, state.settings)
    top = bid_level(state.high_bid, state.config, state.settings) if state.high_bid else 0
    return level > top


def legal_plays(state: State, seat: int) -> list[Card]:
    hand = state.hands[seat]
    trump = state.contract.trump if state.contract else None
    if state.trick:
        led = effective_suit(state.trick[0][1], trump)
        follow = [c for c in hand if effective_suit(c, trump) == led]
        if follow:
            return sorted(set(follow))
    return sorted(set(hand))


def _choices(hand: tuple[Card, ...], k: int) -> list[tuple[Card, ...]]:
    return sorted({tuple(sorted(c)) for c in combinations(hand, k)})


def _discard_count(state: State) -> int:
    return state.config.swap_per_partner * len(state.sitting_out)


def legal_actions(state: State, seat: int) -> list[Action]:
    """Every action `seat` may take now. A deal is not listed: the caller brings the deck."""
    if state.phase is Phase.BID and state.to_act == seat:
        return [Pass(seat), *(PlaceBid(seat, b) for b in _all_bids(state) if _bid_ok(state, b))]
    if state.phase is Phase.GIVE and seat in state.sitting_out - state.given:
        k = state.config.swap_per_partner
        return [Give(seat, c) for c in _choices(state.hands[seat], k)]
    if state.phase is Phase.DISCARD and state.to_act == seat:
        return [Discard(seat, c) for c in _choices(state.hands[seat], _discard_count(state))]
    if state.phase is Phase.PLAY and state.to_act == seat:
        return [Play(seat, c) for c in legal_plays(state, seat)]
    return []


def _contains(hand: tuple[Card, ...], cards: tuple[Card, ...]) -> bool:
    return not Counter(cards) - Counter(hand)


# --- deciding ------------------------------------------------------------------------


def apply(state: State, action: Action) -> tuple[State, list[Event]]:
    """Check an action and return the new state with the events it caused.

    Raises IllegalAction, leaving nothing changed, if the action is not allowed.
    """
    events: list[Event] = []

    def emit(event: Event) -> None:
        nonlocal state
        events.append(event)
        state = reduce(state, event)

    cfg = state.config
    if state.phase is Phase.OVER:
        raise IllegalAction("the game is over")

    match action:
        case Deal(seat, order):
            if state.phase is not Phase.DEAL or seat != state.dealer:
                raise IllegalAction("only the dealer deals, between hands")
            if Counter(order) != Counter(cfg.deck()):
                raise IllegalAction("the deck is not the table's deck")
            hands = tuple(tuple(order[s :: cfg.seats]) for s in range(cfg.seats))
            emit(HandDealt(state.dealer, hands))
        case PlaceBid(seat, bid):
            if state.phase is not Phase.BID or state.to_act != seat:
                raise IllegalAction("not your turn to bid")
            if not _bid_ok(state, bid):
                raise IllegalAction("a bid must be a higher number than the last")
            emit(BidPlaced(seat, bid))
        case Pass(seat):
            if state.phase is not Phase.BID or state.to_act != seat:
                raise IllegalAction("not your turn to bid")
            emit(Passed(seat))
        case Give(seat, cards):
            if state.phase is not Phase.GIVE or seat not in state.sitting_out - state.given:
                raise IllegalAction("you are not passing cards now")
            if len(cards) != cfg.swap_per_partner or not _contains(state.hands[seat], cards):
                raise IllegalAction("pass exactly the right number of cards from your hand")
            emit(CardsGiven(seat, cards))
        case Discard(seat, cards):
            if state.phase is not Phase.DISCARD or state.to_act != seat:
                raise IllegalAction("not your turn to discard")
            if len(cards) != _discard_count(state) or not _contains(state.hands[seat], cards):
                raise IllegalAction("discard exactly the right number of cards from your hand")
            emit(Discarded(seat, cards))
        case Play(seat, card):
            if state.phase is not Phase.PLAY or state.to_act != seat:
                raise IllegalAction("not your turn to play")
            if card not in legal_plays(state, seat):
                raise IllegalAction("you must follow suit and play a card you hold")
            emit(CardPlayed(seat, card))
    while (follow := _follow_up(state)) is not None:
        emit(follow)
    return state, events


def _follow_up(state: State) -> Event | None:
    """The event that follows automatically from the state, if any: bidding closing, a trick
    won, a hand scored, a game won."""
    cfg = state.config
    if state.phase is Phase.BID and state.bids_taken == cfg.seats:
        if state.high_bid is None:
            return BiddingClosed(None, None)
        return BiddingClosed(state.high_bidder, state.high_bid)
    if state.contract is None or state.declarer is None:
        return None
    if state.phase is Phase.PLAY and len(state.trick) == cfg.seats - len(state.sitting_out):
        winner = trick_winner(state.trick, state.contract.trump)
        return TrickWon(winner, tuple(card for _, card in state.trick))
    if state.phase is Phase.PLAY and not state.trick and len(state.taken) == cfg.hand_size:
        return HandScored(
            score_hand(cfg, state.settings, state.contract, state.declarer, state.tricks_won)
        )
    if state.phase is Phase.DEAL and len(state.taken) == cfg.hand_size:
        team = game_winner(
            cfg,
            state.settings,
            state.contract,
            state.declarer,
            state.tricks_won,
            state.scores,
        )
        return None if team is None else GameWon(team)
    return None
