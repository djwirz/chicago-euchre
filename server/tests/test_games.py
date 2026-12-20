"""Whole games over the real protocol, played by scripted phones making random legal moves."""

import random

import pytest
from chicago_euchre import FOUR, Phase, all_cards
from starlette.testclient import TestClient

from chicago_euchre_server.bots import pick_request
from chicago_euchre_server.tables import Tables

from .helpers import Phone

MAX_MOVES = 6000


def play_to_the_end(tc: TestClient, tables: Tables, seed: int, drops: bool) -> tuple[int, int]:
    """Four phones play until the game is over. Returns (moves made, drops and rejoins)."""
    rng = random.Random(seed)
    phones = [Phone(tc, n) for n in ("Ann", "Bo", "Cy", "Di")]
    code = phones[0].connect(None).table
    for i, phone in enumerate(phones[1:], start=1):
        phone.connect(code)
        for earlier in phones[:i]:
            earlier.next_view()
    try:
        return _play(phones, code, tables, rng, drops)
    finally:
        for p in phones:
            if p.connected:
                p.drop()


def _play(
    phones: list[Phone], code: str, tables: Tables, rng: random.Random, drops: bool
) -> tuple[int, int]:
    table = tables.tables[code]
    moves = rejoins = 0
    while True:
        assert table.state is not None
        # Cards add up (invariant 3), whatever the phones are doing.
        assert all_cards(table.state) == __import__("collections").Counter(FOUR.deck())
        view = next(p for p in phones if p.client).client.view  # type: ignore[union-attr]
        assert view is not None
        if view.phase == "over":
            break
        assert moves < MAX_MOVES, "the game did not finish"
        if drops and rng.random() < 0.03:
            # A phone drops and comes back with its token: same seat, same hand.
            victim = rng.choice(phones)
            assert victim.client and victim.client.view
            before = (victim.client.view.you, victim.client.view.hand)
            victim.drop()
            for p in phones:
                if p is not victim:
                    p.next_view()
            again = victim.connect(code)
            assert (again.you, again.hand) == before
            for p in phones:
                if p is not victim:
                    p.next_view()
            rejoins += 1
            continue
        actor = phones[view.acting[0]]
        assert actor.client and actor.client.view
        kind, fields = pick_request(actor.client.view, rng, bid_chance=0.5)
        actor.client.request(kind, **fields)
        for p in phones:
            p.next_view()
        moves += 1
    # Every view every phone ever received parsed against the schema (Client.receive does it)
    # and was addressed to that phone's own seat.
    for seat, phone in enumerate(phones):
        assert phone.seen and all(raw["you"] == seat for raw in phone.seen)
    return moves, rejoins


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_four_phones_play_a_whole_game_to_a_winner(
    fast_tc: TestClient, tables: Tables, seed: int
) -> None:
    moves, _ = play_to_the_end(fast_tc, tables, seed, drops=False)
    assert moves > 40
    (table,) = tables.tables.values()
    assert table.state is not None and table.state.phase is Phase.OVER
    winner = table.state.winner
    assert winner is not None and table.state.scores[winner] >= table.settings.winning_score


@pytest.mark.parametrize("seed", [4, 5])
def test_phones_that_drop_and_rejoin_do_not_disturb_the_game(
    fast_tc: TestClient, tables: Tables, seed: int
) -> None:
    _, rejoins = play_to_the_end(fast_tc, tables, seed, drops=True)
    assert rejoins > 0


def test_nothing_can_be_played_once_the_game_is_over(fast_tc: TestClient, tables: Tables) -> None:
    play_to_the_end(fast_tc, tables, 1, drops=False)
    (table,) = tables.tables.values()
    # Reconnect a phone after the end: it sees the finished game and cannot act.
    ann = Phone(fast_tc, "Ann")
    ann.token = table.players[0].token
    view = ann.connect(table.code)
    assert view.phase == "over" and view.legal == [] and view.acting == []
    assert ann.client
    ann.client.request("pass")
    reply = ann.client.receive()
    assert reply.type == "rejected"
    ann.drop()
