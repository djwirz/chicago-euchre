"""A table read back from its log: after a restart, and when the log will not do (ADR 0014)."""

import asyncio
import json
import logging
import random
import secrets
from collections.abc import Callable, Iterator
from dataclasses import asdict
from pathlib import Path
from typing import Any

import psycopg
import pytest
from chicago_euchre import Settings
from fastapi import WebSocketDisconnect
from starlette.testclient import TestClient

from chicago_euchre_server.app import create_app
from chicago_euchre_server.replay import replay
from chicago_euchre_server.store import (
    Commit,
    EventStore,
    Loaded,
    MemoryStore,
    SeatRecord,
    Stored,
    StoreError,
    TableRecord,
    digest,
)
from chicago_euchre_server.store_postgres import PostgresStore
from chicago_euchre_server.tables import Table, Tables

from .helpers import Client, Phone
from .postgres import database_url
from .test_log import SpyStore, play_a_game, request, seat
from .test_wire import act, drop_all, seat_four

RECORDING = Path(__file__).parent / "data" / "game_rules_1.json"
MakeStore = Callable[[], EventStore]


@pytest.fixture(params=["memory", "postgres"])
def make_store(request: pytest.FixtureRequest) -> Iterator[MakeStore]:
    """Each call is a store as a newly started server would make it, over the same data."""
    if request.param == "memory":
        store = MemoryStore()
        yield lambda: store
        return
    url, schema = database_url(), f"test_{secrets.token_hex(8)}"
    yield lambda: PostgresStore(url, schema=schema)
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE')


def server(store: EventStore, seed: int = 7) -> TestClient:
    tables = Tables(settings=Settings(winning_score=10), rng=random.Random(seed), store=store)
    return TestClient(create_app(tables=tables, burst=10**9, per_second=1e9))


def what_is_seen(phone: Phone) -> dict[str, Any]:
    assert phone.client and phone.client.view
    view = phone.client.view.model_dump()
    for per_connection in ("notice", "ack", "players"):
        del view[per_connection]
    return view


def refused(tc: TestClient, code: str, token: str | None, close_code: int) -> None:
    with tc.websocket_connect("/ws") as ws:
        client = Client(ws, [])
        client.hello("Ann", table=code, token=token)
        with pytest.raises(WebSocketDisconnect) as closed:
            client.ws.receive_text()
        assert closed.value.code == close_code


def reconnect(phones: list[Phone], tc: TestClient, code: str) -> None:
    for i, phone in enumerate(phones):
        phone.tc = tc
        phone.connect(code)
        for earlier in phones[:i]:
            earlier.next_view()


# --- after a restart -------------------------------------------------------------------


def test_a_game_carries_on_after_a_restart(make_store: MakeStore) -> None:
    rng = random.Random(5)
    with server(make_store()) as before:
        phones, code = seat_four(before)
        for _ in range(30):
            act(phones, rng)
        seen = [what_is_seen(p) for p in phones]
        drop_all(phones)

    with server(make_store(), seed=8) as after:
        first = phones[0]
        first.tc = after
        view = first.connect(code)
        assert what_is_seen(first) == seen[0]
        assert [p.away for p in view.players] == [False, True, True, True]
        first.drop()
        reconnect(phones, after, code)
        assert [what_is_seen(p) for p in phones] == seen
        assert phones[0].client and phones[0].client.view
        for _ in range(3000):
            if phones[0].client.view.phase == "over":
                break
            act(phones, rng)
        assert phones[0].client.view.phase == "over"
        drop_all(phones)


def test_a_restart_before_four_have_joined_keeps_the_seats(make_store: MakeStore) -> None:
    phones = [Phone(None, n) for n in ("Ann", "Bo", "Cy", "Di")]
    with server(make_store()) as before:
        phones[0].tc = phones[1].tc = before
        code = phones[0].connect(None).table
        phones[1].connect(code)
        drop_all(phones[:2])

    with server(make_store()) as after:
        reconnect(phones, after, code)
        assert [p.client.view.you for p in phones if p.client and p.client.view] == [0, 1, 2, 3]
        assert phones[3].client and phones[3].client.view
        assert phones[3].client.view.phase == "bid" and len(phones[3].client.view.hand) == 10
        drop_all(phones)


def test_after_a_restart_a_stranger_gets_only_a_seat_that_was_given_up(
    make_store: MakeStore,
) -> None:
    with server(make_store()) as before:
        phones, code = seat_four(before)
        drop_all(phones)
    with server(make_store()) as after:
        refused(after, code, "not-a-token", 4003)
        cy = phones[2]
        cy.tc = after
        cy.connect(code)
        assert cy.client
        cy.client.request("leave")
        with pytest.raises(WebSocketDisconnect):
            cy.client.ws.receive_text()
        cy.closed_by_server()
    with server(make_store()) as later:
        ed = Phone(later, "Ed")
        ed.token = "not-a-token"
        view = ed.connect(code)
        assert view.you == 2 and view.notice and len(view.hand) == 10
        ed.drop()


def test_a_game_reads_back_the_same_part_way_through() -> None:
    """State, public log and move are all a view is built from, besides who is connected.
    Checked every few moves: every one would replay the whole game each time."""
    store = MemoryStore()
    given = steps = 0

    async def same(table: Table) -> None:
        nonlocal steps
        steps += 1
        if steps % 13 and not (table.state and table.state.winner is not None):
            return
        loaded = await store.load(digest(table.code))
        assert loaded is not None
        found = replay(loaded)
        assert (found.state, found.log, found.move, found.seq) == (
            table.state,
            table.log,
            table.move,
            table.seq,
        )

    for seed in (1, 2, 3, 4):
        tables = Tables(settings=Settings(winning_score=10), rng=random.Random(seed), store=store)
        table = asyncio.run(play_a_game(tables, seed, same))
        loaded = asyncio.run(store.load(digest(table.code)))
        assert loaded is not None
        given += sum(e.type == "chicago_euchre.cards_given" for e in loaded.events)
    assert given, "no game went alone: change the seeds"


def test_a_game_recorded_earlier_still_reads_back() -> None:
    """If this fails, a change altered what old logs mean: raise `RULES_VERSION` (ADR 0014),
    or keep the old behaviour. Do not record the game again to make it pass."""
    saved = json.loads(RECORDING.read_text())
    loaded = Loaded(
        TableRecord(**saved["table"]),
        saved["move"],
        tuple(SeatRecord(**s) for s in saved["seats"]),
        tuple(Stored(**e) for e in saved["events"]),
    )
    found = replay(loaded)
    assert found.state is not None
    assert list(found.state.scores) == saved["scores"] and found.state.winner == saved["winner"]
    assert any(e.type == "chicago_euchre.cards_given" for e in loaded.events)


# --- one reading, and a copy that has fallen behind ------------------------------------


class CountsLoads(SpyStore):
    loads = 0

    async def load(self, code_hash: str) -> Loaded | None:
        self.loads += 1
        await asyncio.sleep(0.01)
        return await super().load(code_hash)


def test_phones_arriving_together_share_one_reading() -> None:
    store = CountsLoads()

    async def run() -> None:
        table, _ = await seat(Tables(store=store), "AB")
        restarted = Tables(store=store)
        both = await asyncio.gather(*(restarted.sit(table.code, None, n) for n in "CD"))
        assert store.loads == 1 and both[0][0] is both[1][0]
        assert sorted(player.seat for _, player, _ in both) == [2, 3]
        assert not restarted.loading

    asyncio.run(run())


def test_a_server_whose_copy_is_behind_reads_the_table_again() -> None:
    """A deploy can leave two servers on one store for a moment."""
    store = MemoryStore()
    with server(store) as old:
        phones, code = seat_four(old)
        ann, bo = phones[0], phones[1]

        async def elsewhere() -> None:
            other = Tables(settings=Settings(winning_score=10), store=store)
            table, player, _ = await other.sit(code, bo.token, "Bo")
            assert await table.handle(player, request(table, "pass")) is None

        asyncio.run(elsewhere())
        assert bo.client
        bo.client.request("pass")  # from the old copy's view
        with pytest.raises(WebSocketDisconnect) as closed:
            bo.client.ws.receive_text()
        assert closed.value.code == 1013
        bo.closed_by_server()
        assert ann.client
        with pytest.raises(WebSocketDisconnect):
            while True:
                ann.client.ws.receive_text()
        ann.closed_by_server()
        for phone in phones[2:]:
            assert phone.client
            with pytest.raises(WebSocketDisconnect):
                while True:
                    phone.client.ws.receive_text()
            phone.closed_by_server()
        assert bo.connect(code).move == 2
        bo.drop()


def test_a_store_that_cannot_be_read_is_tried_again_and_nothing_is_frozen() -> None:
    class Away(MemoryStore):
        away = False

        async def load(self, code_hash: str) -> Loaded | None:
            if self.away:
                raise StoreError("no answer")
            return await super().load(code_hash)

    store = Away()
    with server(store) as before:
        ann = Phone(before, "Ann")
        code = ann.connect(None).table
        ann.drop()
    with server(store) as after:
        store.away = True
        refused(after, code, ann.token, 1013)
        store.away = False
        ann.tc = after
        assert ann.connect(code).you == 0
        ann.drop()


# --- a log that will not do ------------------------------------------------------------


def another_card(rows: list[dict[str, Any]]) -> None:
    played = next(r for r in rows if r["type"] == "chicago_euchre.card_played")
    played["data"]["card"]["rank"] = 10 if played["data"]["card"]["rank"] != 10 else 11


def a_gap(rows: list[dict[str, Any]]) -> None:
    del rows[5]


def nonsense(rows: list[dict[str, Any]]) -> None:
    rows[-1]["cause"] = {"id": "x"}


def a_missing_end(rows: list[dict[str, Any]]) -> None:
    del rows[-1]


@pytest.mark.parametrize(
    ("damage", "why"),
    [
        (another_card, "events_differ"),
        (a_gap, "envelope"),
        (nonsense, "unreadable"),
        (a_missing_end, "move"),
        ("move", "move"),
        ("rules_version", "rules_version"),
    ],
)
def test_a_log_that_does_not_replay_is_frozen_and_left_alone(
    damage: Any, why: str, caplog: pytest.LogCaptureFixture
) -> None:
    store = MemoryStore()
    with server(store) as before:
        phones, code = seat_four(before)
        rng = random.Random(2)
        while phones[0].client and phones[0].client.view and not phones[0].client.view.trick:
            act(phones, rng)
        drop_all(phones)
    (held,) = store._tables.values()
    if damage == "move":
        held.move += 1
    elif damage == "rules_version":
        held.table = TableRecord(**{**asdict(held.table), "rules_version": 0})
    else:
        rows = [json.loads(r) for r in held.rows]
        damage(rows)
        held.rows = [json.dumps(r) for r in rows]
    stored = list(held.rows)

    caplog.set_level(logging.INFO, logger="chicago_euchre")
    with server(store) as after:
        refused(after, code, phones[0].token, 4004)
        refused(after, code, phones[1].token, 4004)
    assert held.frozen and held.rows == stored
    lines = [json.loads(r.getMessage()) for r in caplog.records]
    assert [x["why"] for x in lines if x["event"] == "table_frozen"] == [why]
    assert "rank" not in caplog.text and "suit" not in caplog.text


# --- retention -------------------------------------------------------------------------


def test_the_server_expires_old_tables_when_it_starts() -> None:
    asked: list[int] = []

    class Expiring(MemoryStore):
        async def expire(self, days: int) -> int:
            asked.append(days)
            return 2

    store = Expiring()
    with TestClient(create_app(tables=Tables(store=store), keep_days=9)) as tc:
        tc.get("/healthz")
    assert asked == [9]
    with pytest.raises(ValueError, match="keep_days"):
        create_app(keep_days=0)


def test_postgres_deletes_only_what_nobody_has_touched_for_long() -> None:
    from .postgres import postgres_store
    from .test_store import TABLE, commit

    async def run() -> None:
        async with postgres_store() as store:
            await store.create_table(TABLE, commit("a"))
            other = TableRecord("log-2", "code-2", "ref2", {}, {}, 1)
            await store.create_table(other, Commit(commit("b").entries, 0, ()))
            async with await psycopg.AsyncConnection.connect(
                database_url(), autocommit=True
            ) as conn:
                await conn.execute(
                    f'UPDATE "{store.schema}".tables'
                    " SET last_active_at = now() - interval '57 days' WHERE id = 'log-1'"
                )
            assert await store.expire(58) == 0
            assert await store.expire(56) == 1
            assert await store.load(TABLE.code_hash) is None
            assert not await store.has(TABLE.id, "a") and await store.has("log-2", "b")

    asyncio.run(run())
