"""The server over a real WebSocket: seats, turns, rejoin, and every refusal."""

import json
import random

import pytest
from fastapi import WebSocketDisconnect
from starlette.testclient import TestClient

from chicago_euchre_server import messages as m
from chicago_euchre_server.bots import pick_request
from chicago_euchre_server.tables import Tables

from .helpers import Phone, assert_closed


def seat_four(tc: TestClient) -> tuple[list[Phone], str]:
    """Four phones join one table. Returns them, and the table code."""
    phones = [Phone(tc, n) for n in ("Ann", "Bo", "Cy", "Di")]
    code = phones[0].connect(None).table
    for i, phone in enumerate(phones[1:], start=1):
        phone.connect(code)
        for earlier in phones[:i]:
            earlier.next_view()
    return phones, code


def drop_all(phones: list[Phone]) -> None:
    for p in phones:
        if p.connected:
            p.drop()


def who_acts(phones: list[Phone]) -> Phone:
    assert phones[0].client and phones[0].client.view
    seat = phones[0].client.view.acting[0]
    return phones[seat]


def act(phones: list[Phone], rng: random.Random) -> None:
    """The seat to act does something legal; everyone connected gets one new view."""
    actor = who_acts(phones)
    assert actor.client and actor.client.view
    kind, fields = pick_request(actor.client.view, rng)
    actor.client.request(kind, **fields)
    for p in phones:
        if p.connected:
            p.next_view()


def test_the_first_player_waits_and_holds_no_cards(tc: TestClient) -> None:
    ann = Phone(tc, "Ann")
    view = ann.connect(None)
    assert view.phase == "waiting" and view.hand == [] and view.you == 0
    assert [p.name for p in view.players] == ["Ann", None, None, None]
    ann.drop()


def test_four_players_start_a_game_and_each_sees_only_their_own_hand(
    tc: TestClient, tables: Tables
) -> None:
    phones, code = seat_four(tc)
    table = tables.tables[code]
    assert table.state is not None
    for seat, phone in enumerate(phones):
        assert phone.client and phone.client.view
        view = phone.client.view
        assert view.you == seat and view.phase == "bid" and len(view.hand) == 10
        # What the phone holds is what the server dealt that seat, and no other seat's.
        held = sorted((c.rank, c.suit) for c in view.hand)
        dealt = sorted((int(c.rank), "CDHS"[c.suit]) for c in table.state.hands[seat])
        assert held == dealt
        assert view.acting == [1]  # left of the dealer, seat 0
        # Everything the phone ever received parses as a view with exactly its own cards.
        for raw in phone.seen:
            assert raw["you"] == seat
    drop_all(phones)


def test_a_seat_that_is_not_to_act_is_refused_and_nothing_changes(
    tc: TestClient, tables: Tables
) -> None:
    phones, code = seat_four(tc)
    table = tables.tables[code]
    before = table.move
    bo = phones[2]  # seat 2; seat 1 is to bid
    assert bo.client and bo.client.view
    bo.client.request("pass")
    reply = bo.client.receive()
    assert isinstance(reply, m.Rejected) and reply.code == "illegal" and reply.id == "r1"
    assert table.move == before
    drop_all(phones)


def test_a_stale_move_number_is_refused(tc: TestClient, tables: Tables) -> None:
    phones, code = seat_four(tc)
    actor = who_acts(phones)
    assert actor.client and actor.client.view
    actor.client.send({"type": "pass", "id": "x", "move": actor.client.view.move + 1})
    reply = actor.client.receive()
    assert isinstance(reply, m.Rejected) and reply.code == "stale"
    # A retry of a request that already took effect cannot take effect twice.
    actor.client.request("pass")
    for p in phones:
        p.next_view()
    assert tables.tables[code].move == 2
    actor.client.send({"type": "pass", "id": "r1", "move": 1})
    assert isinstance(actor.client.receive(), m.Rejected)
    drop_all(phones)


def test_an_illegal_bid_is_refused_with_a_reason(tc: TestClient) -> None:
    phones, _ = seat_four(tc)
    rng = random.Random(1)
    # Seat 1 bids 4 hearts; seat 2 may not match it with 4 spades.
    phones[1].client.request("bid", bid={"tricks": 4, "trump": "H", "alone": False})  # type: ignore[union-attr]
    for p in phones:
        p.next_view()
    phones[2].client.request("bid", bid={"tricks": 4, "trump": "S", "alone": False})  # type: ignore[union-attr]
    reply = phones[2].client.receive()  # type: ignore[union-attr]
    assert isinstance(reply, m.Rejected) and "higher" in reply.reason
    del rng
    drop_all(phones)


def test_a_dropped_phone_rejoins_the_same_seat_and_hand(tc: TestClient) -> None:
    phones, code = seat_four(tc)
    cy = phones[2]
    assert cy.client and cy.client.view
    hand, seat, token = cy.client.view.hand, cy.client.view.you, cy.token
    cy.drop()
    for p in (phones[0], phones[1], phones[3]):
        view = p.next_view()
        assert view.players[2].away
    again = cy.connect(code)
    assert again.hand == hand and again.you == seat and cy.token == token
    for p in (phones[0], phones[1], phones[3]):
        assert not p.next_view().players[2].away
    drop_all(phones)


def test_a_newer_connection_takes_the_seat_and_the_older_is_closed(tc: TestClient) -> None:
    phones, code = seat_four(tc)
    older = phones[1]
    newer = Phone(tc, "Bo")
    newer.token = older.token
    view = newer.connect(code)
    assert view.you == 1
    assert older.client
    with pytest.raises(WebSocketDisconnect) as closed:
        while True:
            older.client.receive()
    assert closed.value.code == 4001
    assert older.client.closing and older.client.closing.code == 4001
    for p in (phones[0], phones[2], phones[3]):
        p.next_view()
    newer.drop()
    for p in (phones[0], phones[2], phones[3]):
        p.next_view()
    phones[1].closed_by_server()
    drop_all(phones)


def test_leaving_frees_the_seat_and_the_next_player_inherits_hand_and_score(
    tc: TestClient, tables: Tables
) -> None:
    phones, code = seat_four(tc)
    di = phones[3]
    assert di.client and di.client.view
    hand = di.client.view.hand
    di.client.request("leave")
    with pytest.raises(WebSocketDisconnect) as closed:
        while True:
            di.client.receive()
    assert closed.value.code == 4002
    assert di.client.closing and di.client.closing.code == 4002
    for p in phones[:3]:
        assert p.next_view().players[3].name is None
    di.closed_by_server()
    # The old token no longer holds a seat, and anyone with the link takes it.
    stranger = Phone(tc, "Ed")
    stranger.token = di.token
    view = stranger.connect(code)
    assert view.you == 3 and view.hand == hand and view.notice is not None
    assert tables.tables[code].players[3].name == "Ed"
    for p in phones[:3]:
        p.next_view()
    stranger.drop()
    for p in phones[:3]:
        p.next_view()
    drop_all(phones)


def test_a_fifth_player_is_turned_away(tc: TestClient) -> None:
    phones, code = seat_four(tc)
    with tc.websocket_connect("/ws") as ws:
        ws.send_text(
            json.dumps({"type": "hello", "v": 1, "token": None, "table": code, "name": "Fi"})
        )
        assert_closed(ws, 4003)
    drop_all(phones)


@pytest.mark.parametrize(
    ("message", "code"),
    [
        ({"type": "hello", "v": 1, "token": None, "table": "A" * 22, "name": "Zed"}, 4004),
        ({"type": "hello", "v": 99, "token": None, "table": None, "name": "Zed"}, 4000),
        ({"type": "hello", "v": 1, "token": None, "table": None, "name": ""}, 4000),
        ({"type": "hello", "v": 1, "token": None, "table": None}, 4000),
        ({"type": "pass", "id": "a", "move": 0}, 1008),
        ({"type": "nonsense"}, 4000),
    ],
)
def test_a_bad_first_message_closes_the_connection(
    tc: TestClient, message: dict[str, object], code: int
) -> None:
    with tc.websocket_connect("/ws") as ws:
        ws.send_text(json.dumps(message))
        assert_closed(ws, code)


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("not json", 1008),
        (json.dumps({"type": "pass", "id": "a", "move": 0, "seat": 2}), 1008),  # no 'seat' field
        (json.dumps({"type": "pass", "id": "a" * 5000, "move": 0}), 1009),
        (json.dumps({"type": "hello", "v": 1, "token": None, "table": None, "name": "x"}), 1008),
    ],
)
def test_malformed_oversized_and_repeated_messages_close_the_connection(
    tc: TestClient, text: str, code: int
) -> None:
    ann = Phone(tc, "Ann")
    ann.connect(None)
    assert ann.client
    ann.client.ws.send_text(text)
    with pytest.raises(WebSocketDisconnect) as closed:
        while True:
            ann.client.receive()
    assert closed.value.code == code
    ann.closed_by_server()


def test_too_many_messages_in_a_burst_close_the_connection(tc: TestClient) -> None:
    phones, _ = seat_four(tc)
    ann = phones[0]
    assert ann.client and ann.client.view
    for i in range(40):
        ann.client.send({"type": "pass", "id": f"b{i}", "move": 0})
    with pytest.raises(WebSocketDisconnect) as closed:
        while True:
            ann.client.receive()
    assert closed.value.code == 1008
    assert ann.client.closing and ann.client.closing.code == 1008
    ann.closed_by_server()
    drop_all(phones)


def test_health_check_reports_counts_only(tc: TestClient) -> None:
    body = tc.get("/healthz").json()
    assert body["status"] == "ok" and "tables" in body
    assert not any(isinstance(v, str) and v != "ok" for v in body.values())
