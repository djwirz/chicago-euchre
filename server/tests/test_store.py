"""The store's contract. A second store (Postgres) has to pass these as they are."""

import asyncio
from collections.abc import Callable

import pytest

from chicago_euchre_server.store import (
    Commit,
    Conflict,
    Entry,
    EventStore,
    MemoryStore,
    SeatRecord,
    StoreError,
    TableRecord,
)

TABLE = TableRecord("log-1", "code-hash", "ref1", {"seats": 4}, {"winning_score": 40}, 1)
ANN = SeatRecord(0, "Ann", "ann-hash")
BO = SeatRecord(1, "Bo", "bo-hash")


def commit(*ids: str, move: int = 0, seats: tuple[SeatRecord, ...] = (ANN,)) -> Commit:
    entries = tuple(Entry(i, "chicago_euchre.passed", 1, {"id": i}, {"seat": 0}) for i in ids)
    return Commit(entries, move, seats)


@pytest.fixture(params=[MemoryStore])
def make_store(request: pytest.FixtureRequest) -> Callable[[], EventStore]:
    factory: Callable[[], EventStore] = request.param
    return factory


def test_events_are_numbered_from_one_without_gaps(make_store: Callable[[], EventStore]) -> None:
    async def run() -> None:
        store = make_store()
        await store.create_table(TABLE, commit("a", "b"))
        await store.append(TABLE.id, 2, commit("c", "d", move=1, seats=(ANN, BO)))
        loaded = await store.load("code-hash")
        assert loaded is not None
        assert loaded.table == TABLE and loaded.move == 1 and loaded.seats == (ANN, BO)
        assert [(e.seq, e.id, e.room, e.envelope) for e in loaded.events] == [
            (n, i, "log-1", 1) for n, i in enumerate("abcd", start=1)
        ]
        assert all(e.recorded_at.endswith("Z") for e in loaded.events)

    asyncio.run(run())


@pytest.mark.parametrize("expected_seq", [0, 1, 3])
def test_an_append_anywhere_but_the_end_writes_nothing(
    make_store: Callable[[], EventStore], expected_seq: int
) -> None:
    async def run() -> None:
        store = make_store()
        await store.create_table(TABLE, commit("a", "b"))
        before = await store.load("code-hash")
        with pytest.raises(Conflict):
            await store.append(TABLE.id, expected_seq, commit("c", move=9, seats=()))
        assert await store.load("code-hash") == before

    asyncio.run(run())


def test_a_table_is_created_once_and_an_unknown_one_takes_nothing(
    make_store: Callable[[], EventStore],
) -> None:
    async def run() -> None:
        store = make_store()
        assert await store.load("code-hash") is None
        with pytest.raises(StoreError):
            await store.append(TABLE.id, 0, commit("a"))
        await store.create_table(TABLE, commit("a"))
        with pytest.raises(Conflict):
            await store.create_table(TABLE, commit("b"))

    asyncio.run(run())


def test_the_memory_store_drops_a_forgotten_table() -> None:
    async def run() -> None:
        store = MemoryStore()
        await store.create_table(TABLE, commit("a"))
        await store.forget(TABLE.id)
        assert await store.load("code-hash") is None
        await store.forget(TABLE.id)  # twice is harmless

    asyncio.run(run())
