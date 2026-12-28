"""The server's write path: store first, then change and tell (ADR 0010, ADR 0012)."""

import asyncio
import json
import logging
import random
from collections.abc import Iterator
from itertools import groupby
from typing import Any

import pytest
from chicago_euchre import (
    FOUR,
    Action,
    Bid,
    Card,
    Deal,
    Discard,
    Give,
    Pass,
    PlaceBid,
    Play,
    Rank,
    Settings,
    State,
    Suit,
    apply,
    new_game,
)
from fastapi import WebSocketDisconnect
from starlette.testclient import TestClient

from chicago_euchre_server import messages as m
from chicago_euchre_server.app import create_app
from chicago_euchre_server.bots import pick_request
from chicago_euchre_server.envelope import Cause, event_entry
from chicago_euchre_server.store import (
    Commit,
    InDoubt,
    Loaded,
    MemoryStore,
    SeatRecord,
    Stored,
    StoreError,
    TableRecord,
    digest,
)
from chicago_euchre_server.tables import IDLE_SECONDS, Player, Table, Tables

from .helpers import Client, Phone
from .test_wire import act, drop_all, seat_four, who_acts

SECRET_IN_ERROR = "row (A-spades) was not saved"


class SpyStore(MemoryStore):
    """A memory store that can be made to fail or to wait, and remembers what it was given."""

    def __init__(self) -> None:
        super().__init__()
        self.failing = False
        self.doubt: str | None = None
        """"landed" or "lost": the next append does that, and raises InDoubt."""
        self.gate: asyncio.Event | None = None
        self.records: list[TableRecord] = []
        self.commits: list[Commit] = []

    async def _before(self, commit: Commit) -> None:
        if self.gate:
            await self.gate.wait()
        if self.failing:
            raise StoreError(SECRET_IN_ERROR)
        self.commits.append(commit)

    async def create_table(self, table: TableRecord, commit: Commit) -> None:
        await self._before(commit)
        self.records.append(table)
        await super().create_table(table, commit)

    async def append(self, table_id: str, expected_seq: int, commit: Commit) -> None:
        await self._before(commit)
        doubt, self.doubt = self.doubt, None
        if doubt != "lost":
            await super().append(table_id, expected_seq, commit)
        if doubt:
            raise InDoubt(SECRET_IN_ERROR)

    def events(self, code: str) -> tuple[Stored, ...]:
        return self.loaded(code).events

    def loaded(self, code: str) -> Loaded:
        loaded = asyncio.run(super().load(digest(code)))
        assert loaded is not None
        return loaded


@pytest.fixture
def store() -> SpyStore:
    return SpyStore()


@pytest.fixture
def tables(store: SpyStore) -> Tables:
    return Tables(settings=Settings(winning_score=10), rng=random.Random(7), store=store)


@pytest.fixture
def tc(tables: Tables) -> Iterator[TestClient]:
    with TestClient(create_app(tables=tables, burst=10**9, per_second=1e9)) as client:
        yield client


def snapshot(table: Table) -> tuple[Any, ...]:
    log = table.log
    return (
        table.state,
        table.move,
        table.seq,
        {s: (p.name, p.token) for s, p in table.players.items()},
        (log.hand_number, list(log.bidding), list(log.trick_plays), log.last_hand),
    )


def assert_closed_unsaved(client: Client) -> None:
    with pytest.raises(WebSocketDisconnect) as closed:
        client.ws.receive_text()
    assert closed.value.code == 1013


def refused_hello(tc: TestClient, name: str, table: str | None, token: str | None = None) -> None:
    with tc.websocket_connect("/ws") as ws:
        client = Client(ws, [])
        client.hello(name, table=table, token=token)
        assert_closed_unsaved(client)


# --- a failed write changes nothing ----------------------------------------------------


def test_a_table_that_cannot_be_stored_does_not_exist(
    tc: TestClient, tables: Tables, store: SpyStore
) -> None:
    store.failing = True
    refused_hello(tc, "Ann", None)
    assert tables.tables == {} and tables.opening == 0
    assert tables.stats()["errors"] == 1 and "tables_opened" not in tables.stats()
    store.failing = False
    ann = Phone(tc, "Ann")
    assert ann.connect(None).you == 0
    ann.drop()


def test_a_join_that_cannot_be_stored_takes_no_seat_and_deals_nothing(
    tc: TestClient, tables: Tables, store: SpyStore
) -> None:
    phones = [Phone(tc, n) for n in ("Ann", "Bo", "Cy")]
    code = phones[0].connect(None).table
    for i, phone in enumerate(phones[1:], start=1):
        phone.connect(code)
        for earlier in phones[:i]:
            earlier.next_view()
    table = tables.tables[code]
    before, stored = snapshot(table), store.events(code)

    store.failing = True
    refused_hello(tc, "Di", code)
    assert snapshot(table) == before and store.events(code) == stored and table.state is None

    store.failing = False
    di = Phone(tc, "Di")
    assert di.connect(code).phase == "bid"
    for p in phones:  # the next thing they hear is the join that worked
        assert p.next_view().phase == "bid"
    drop_all([*phones, di])


def test_a_move_that_cannot_be_stored_is_not_made_or_shown(
    tc: TestClient, tables: Tables, store: SpyStore
) -> None:
    phones, code = seat_four(tc)
    table = tables.tables[code]
    before, stored = snapshot(table), store.events(code)
    actor = who_acts(phones)
    assert actor.client

    store.failing = True
    actor.client.request("pass")
    assert_closed_unsaved(actor.client)
    actor.closed_by_server()
    assert snapshot(table) == before and store.events(code) == stored
    for p in phones:
        if p is not actor:  # all they hear is that the phone went
            view = p.next_view()
            assert view.move == before[1] and view.bidding == [] and view.players[1].away

    store.failing = False
    actor.connect(code)
    for p in phones:
        if p is not actor:
            p.next_view()
    act(phones, random.Random(1))
    assert table.move == before[1] + 1
    drop_all(phones)


def test_a_leave_that_cannot_be_stored_keeps_the_seat(
    tc: TestClient, tables: Tables, store: SpyStore
) -> None:
    phones, code = seat_four(tc)
    table = tables.tables[code]
    before = snapshot(table)
    di = phones[3]
    assert di.client
    store.failing = True
    di.client.request("leave")
    assert_closed_unsaved(di.client)
    di.closed_by_server()
    assert snapshot(table) == before
    drop_all(phones)


def test_a_new_name_that_cannot_be_stored_is_not_taken(
    tc: TestClient, tables: Tables, store: SpyStore
) -> None:
    ann = Phone(tc, "Ann")
    code = ann.connect(None).table
    ann.drop()
    store.failing = True
    refused_hello(tc, "Annie", code, ann.token)
    assert tables.tables[code].players[0].name == "Ann"
    ann.connect(code)  # the same name needs no write
    ann.drop()
    store.failing = False
    ann.name = "Annie"
    ann.connect(code)
    assert [s.name for s in store.loaded(code).seats] == ["Annie"]
    ann.drop()


# --- one change at a time --------------------------------------------------------------


async def seat(tables: Tables, names: str = "ABCD") -> tuple[Table, list[Player]]:
    table, first, _ = await tables.sit(None, None, names[0])
    rest = [(await tables.sit(table.code, None, n))[1] for n in names[1:]]
    return table, [first, *rest]


def request(table: Table, kind: str, id_: str = "r", **fields: Any) -> m.Request:
    body = {"type": kind, "id": id_, **fields}
    if kind != "leave":
        body.setdefault("move", table.move)
    parsed = m.client_message.validate_json(json.dumps(body))
    assert not isinstance(parsed, m.Hello)
    return parsed


def test_a_request_made_while_another_is_being_stored_waits_and_is_stale(
    tables: Tables, store: SpyStore
) -> None:
    async def run() -> None:
        table, players = await seat(tables)
        before = snapshot(table)
        store.gate = asyncio.Event()
        passing = request(table, "pass")
        first = asyncio.create_task(table.handle(players[1], passing))
        second = asyncio.create_task(table.handle(players[1], passing))
        await asyncio.sleep(0)
        assert snapshot(table) == before and not first.done() and not second.done()
        store.gate.set()
        assert await first is None
        again = await second
        assert again is not None and again.code == "stale"
        assert table.move == 2

    asyncio.run(run())


def test_two_joining_at_once_get_different_seats(tables: Tables, store: SpyStore) -> None:
    async def run() -> None:
        table, _ = await seat(tables, "A")
        store.gate = asyncio.Event()
        joins = [asyncio.create_task(tables.sit(table.code, None, n)) for n in "BC"]
        await asyncio.sleep(0)
        store.gate.set()
        assert sorted([(await j)[1].seat for j in joins]) == [1, 2]

    asyncio.run(run())


def test_a_request_from_a_seat_given_up_while_it_waited_is_refused(tables: Tables) -> None:
    async def run() -> None:
        table, players = await seat(tables)
        await table.handle(players[1], request(table, "leave"))
        await tables.sit(table.code, None, "Ed")  # takes seat 1 and its hand
        reply = await table.handle(players[1], request(table, "pass"))
        assert reply is not None and reply.code == "stale" and table.move == 1

    asyncio.run(run())


def test_an_idle_table_is_forgotten_by_the_memory_store_too(
    store: SpyStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = [0.0]
    tables = Tables(clock=lambda: now[0], store=store)
    monkeypatch.setattr("chicago_euchre_server.tables.MAX_TABLES", 1)

    async def run() -> None:
        old, _, _ = await tables.sit(None, None, "Ann")
        now[0] = IDLE_SECONDS + 1
        await tables.sit(None, None, "Bo")
        assert await store.load(digest(old.code)) is None and len(tables.tables) == 1

    asyncio.run(run())


# --- a write nobody answered ------------------------------------------------------------


@pytest.mark.parametrize("doubt", ["landed", "lost"])
def test_a_move_in_doubt_is_made_only_if_the_log_has_it(
    tables: Tables, store: SpyStore, doubt: str
) -> None:
    async def run() -> None:
        table, players = await seat(tables)
        before = snapshot(table)
        store.doubt = doubt
        with pytest.raises(InDoubt):
            await table.handle(players[1], request(table, "pass"))
        assert snapshot(table) == before
        await table.join("B", players[1].token)  # the phone reconnects
        loaded = await store.load(digest(table.code))
        assert loaded is not None
        assert table.move == loaded.move == (2 if doubt == "landed" else 1)
        assert table.seq == len(loaded.events) and len(table.log.bidding) == table.move - 1
        actor = players[table.view(players[0]).acting[0]]
        assert await table.handle(actor, request(table, "pass")) is None

    asyncio.run(run())


def test_the_next_seats_request_finds_an_unconfirmed_move(tables: Tables, store: SpyStore) -> None:
    async def run() -> None:
        table, players = await seat(tables)
        unheard = request(table, "pass")
        store.doubt = "landed"
        with pytest.raises(InDoubt):
            await table.handle(players[1], unheard)
        reply = await table.handle(players[2], request(table, "pass"))  # from the old view
        assert reply is not None and reply.code == "stale" and table.move == 2

    asyncio.run(run())


def test_a_fourth_join_in_doubt_deals_but_frees_the_seat_nobody_was_told_of(
    tables: Tables, store: SpyStore
) -> None:
    async def run() -> None:
        table, _ = await seat(tables, "ABC")
        store.doubt = "landed"
        with pytest.raises(InDoubt):
            await tables.sit(table.code, None, "D")
        _, di, _ = await tables.sit(table.code, None, "Di")
        assert di.seat == 3 and table.state is not None and table.move == 1
        assert [e.type.split(".")[1] for e in (await loaded_events(store, table))][-4:] == [
            "seat_taken",
            "hand_dealt",
            "seat_left",
            "seat_taken",
        ]

    asyncio.run(run())


async def loaded_events(store: SpyStore, table: Table) -> tuple[Stored, ...]:
    loaded = await store.load(digest(table.code))
    assert loaded is not None
    return loaded.events


# --- a phone that goes while it is being seated ------------------------------------------


@pytest.mark.parametrize("already", ["", "ABC"])
def test_a_phone_that_closes_while_being_seated_holds_no_seat(
    store: SpyStore, already: str
) -> None:
    tables = Tables(rng=random.Random(7), store=store)
    app = create_app(tables=tables)

    async def run() -> None:
        code = None
        if already:
            code = (await seat(tables, already))[0].code
        inbox: asyncio.Queue[dict[str, Any]] = asyncio.Queue()
        hello = {"type": "hello", "v": m.VERSION, "token": None, "table": code, "name": "Di"}
        inbox.put_nowait({"type": "websocket.connect"})
        inbox.put_nowait({"type": "websocket.receive", "text": json.dumps(hello)})
        sent: list[Any] = []

        async def send(message: Any) -> None:
            sent.append(message)

        scope = {"type": "websocket", "path": "/ws", "headers": [], "query_string": b""}
        store.gate = asyncio.Event()
        phone = asyncio.create_task(app(scope, inbox.get, send))
        await asyncio.sleep(0.05)
        inbox.put_nowait({"type": "websocket.disconnect", "code": 1001})
        await asyncio.sleep(0.05)
        store.gate.set()
        await asyncio.wait_for(phone, 5)

        (table,) = tables.tables.values()
        assert sorted(table.players) == list(range(len(already)))
        assert [s.name for s in (await loaded_seats(store, table))] == list(already)
        assert [m_["type"] for m_ in sent] == ["websocket.accept"]

    asyncio.run(run())


async def loaded_seats(store: SpyStore, table: Table) -> tuple[SeatRecord, ...]:
    loaded = await store.load(digest(table.code))
    assert loaded is not None
    return loaded.seats


# --- what the log holds ------------------------------------------------------------------


async def play_a_game(tables: Tables, seed: int) -> Table:
    """Play to the end without sockets, bidding rarely enough that hands get thrown in, with
    one seat given up and taken again on the way."""
    rng = random.Random(seed)
    table, players = await seat(tables)
    moves = 0
    while table.state is not None and table.state.winner is None:
        assert moves < 6000
        if moves == 7:
            gone = players[2]
            await table.handle(gone, request(table, "leave", "bye"))
            players[2] = (await tables.sit(table.code, None, "Ed"))[1]
        views = [table.view(p) for p in players]
        actor = views[0].acting[0]
        kind, fields = pick_request(views[actor], rng, bid_chance=0.2)
        assert (
            await table.handle(players[actor], request(table, kind, f"m{moves}", **fields)) is None
        )
        moves += 1
    return table


def card(data: dict[str, Any]) -> Card:
    return Card(Suit("CDHS".index(data["suit"])), Rank(data["rank"]))


def action_from(cause: dict[str, Any]) -> Action:
    seat_, body = int(cause["seat"].removeprefix("s")), cause["body"]
    match cause["type"]:
        case "deal":
            return Deal(seat_, tuple(card(c) for c in body["order"]))
        case "bid":
            bid = body["bid"]
            trump = None if bid["trump"] is None else Suit("CDHS".index(bid["trump"]))
            return PlaceBid(seat_, Bid(bid["tricks"], trump, bid["alone"]))
        case "pass":
            return Pass(seat_)
        case "give":
            return Give(seat_, tuple(card(c) for c in body["cards"]))
        case "discard":
            return Discard(seat_, tuple(card(c) for c in body["cards"]))
        case "play":
            return Play(seat_, card(body["card"]))
    raise AssertionError(cause["type"])


def replay(events: tuple[Stored, ...]) -> State:
    """Rebuild the game from the log alone, checking every event against the engine's."""
    opened, rest = events[0], events[1:]
    assert opened.type == "chicago_euchre.table_opened"
    state = new_game(FOUR, Settings(**opened.data["settings"]), opened.data["first_dealer"])
    for _, group in groupby(rest, key=lambda e: e.cause["id"]):
        stored = list(group)
        by = stored[0].cause
        if by["type"] in ("seat_join", "leave"):
            continue
        state, events_ = apply(state, action_from(by))
        cause = Cause(**{**by, "seat": int(by["seat"][1:])})
        derived = [event_entry(e, cause) for e in events_]
        assert [(e.type, e.data) for e in stored] == [
            (d.type, json.loads(json.dumps(d.data))) for d in derived
        ]
    return state


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_the_log_alone_rebuilds_the_game_and_move_counts_accepted_actions(
    tables: Tables, store: SpyStore, seed: int
) -> None:
    table = asyncio.run(play_a_game(tables, seed))
    loaded = store.loaded(table.code)
    events = loaded.events

    assert replay(events) == table.state
    assert [e.seq for e in events] == list(range(1, len(events) + 1)) and table.seq == len(events)

    # ADR 0012: move is the causes a seat sent, plus one for the first deal. No other deal,
    # after a throw-in or a scored hand, counts; nor does taking or leaving a seat.
    by_seat = {e.cause["id"] for e in events if e.cause["origin"] == "seat"}
    assert loaded.move == table.move == len(by_seat) + 1 < table.seq
    deals = [e for e in events if e.type == "chicago_euchre.hand_dealt"]
    assert len(deals) > 2 and all(e.cause["origin"] == "server" for e in deals)
    assert any(e.type == "chicago_euchre.hand_scored" for e in events)
    assert any(
        e.type == "chicago_euchre.bidding_closed" and e.data["declarer"] is None for e in events
    )
    left = [e for e in events if e.type == "chicago_euchre.seat_left"]
    assert [(e.data, e.cause["request_id"]) for e in left] == [({"seat": 2}, "bye")]
    assert sum(e.type == "chicago_euchre.seat_taken" for e in events) == 5


def test_the_store_is_given_hashes_and_never_a_code_or_token(
    tables: Tables, store: SpyStore
) -> None:
    table = asyncio.run(play_a_game(tables, 1))
    loaded = store.loaded(table.code)
    everything = json.dumps([repr(store.records), repr(store.commits), repr(loaded)])
    secrets_ = [table.code, *(p.token for p in table.players.values())]
    assert not any(s in everything for s in secrets_)
    assert loaded.table.code_hash == digest(table.code) and loaded.table.id != table.ref
    assert [s.token_hash for s in loaded.seats] == [
        digest(table.players[s].token) for s in range(4)
    ]


# --- the log never gets out --------------------------------------------------------------


def keys_in(value: Any) -> Iterator[str]:
    if isinstance(value, dict):
        for key, inner in value.items():
            yield key
            yield from keys_in(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from keys_in(inner)


def test_nothing_from_the_log_reaches_a_socket_a_log_line_or_healthz(
    tc: TestClient,
    tables: Tables,
    store: SpyStore,
    caplog: pytest.LogCaptureFixture,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def no_reads(code_hash: str) -> Loaded | None:
        raise AssertionError("the server read the log")

    caplog.set_level(logging.INFO, logger="chicago_euchre")
    phones, code = seat_four(tc)
    real_load = store.load
    monkeypatch.setattr(store, "load", no_reads)
    rng = random.Random(3)
    for _ in range(150):
        assert phones[0].client and phones[0].client.view
        if phones[0].client.view.phase == "over":
            break
        act(phones, rng)
    store.failing = True
    actor = phones[0]
    assert actor.client
    actor.client.request("leave")
    assert_closed_unsaved(actor.client)
    actor.closed_by_server()
    health = tc.get("/healthz").json()
    drop_all(phones)
    monkeypatch.setattr(store, "load", real_load)

    events = store.events(code)
    private = {events[0].room, *(e.id for e in events), *(e.cause["id"] for e in events)}
    frames = [frame for p in phones for frame in p.seen]
    everything = json.dumps([frames, health, [r.getMessage() for r in caplog.records]])
    assert not any(value in everything for value in private)
    assert SECRET_IN_ERROR not in everything and "store_failed" in caplog.text
    assert not {"envelope", "cause", "recorded_at", "room", "data", "hands", "order"} & set(
        keys_in([frames, health, [json.loads(r.getMessage()) for r in caplog.records]])
    )
    assert len(events) > 50  # there was a log to leak
