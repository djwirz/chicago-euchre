"""What only a real database can go wrong at (ADR 0013)."""

import asyncio
from collections.abc import Awaitable, Callable

import psycopg
import pytest
from chicago_euchre import Settings

from chicago_euchre_server.replay import replay
from chicago_euchre_server.store import InDoubt, StoreError, digest
from chicago_euchre_server.store_postgres import Connection, PostgresStore
from chicago_euchre_server.tables import Tables

from .postgres import database_url, postgres_store
from .test_log import play_a_game
from .test_store import ANN, TABLE, commit


class LosesReplies(PostgresStore):
    """Commits, then reports the connection lost: once, or as often as asked."""

    replies_to_lose = 0

    async def _transaction[T](self, work: Callable[[Connection], Awaitable[T]]) -> T:
        result = await super()._transaction(work)
        if self.replies_to_lose:
            self.replies_to_lose -= 1
            raise psycopg.OperationalError("the connection was lost")
        return result


async def kill_connections() -> None:
    """What a database does to idle connections when it goes to sleep."""
    async with await psycopg.AsyncConnection.connect(database_url(), autocommit=True) as conn:
        await conn.execute(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity"
            " WHERE datname = current_database() AND pid <> pg_backend_pid()"
        )


async def seqs(store: PostgresStore) -> list[tuple[int, str]]:
    loaded = await store.load(TABLE.code_hash)
    assert loaded is not None
    return [(e.seq, e.id) for e in loaded.events]


def test_a_write_after_the_connections_dropped_goes_through() -> None:
    async def run() -> None:
        async with postgres_store() as store:
            await store.create_table(TABLE, commit("a"))
            await kill_connections()
            await store.append(TABLE.id, 1, commit("b"))
            await kill_connections()
            assert await seqs(store) == [(1, "a"), (2, "b")]

    asyncio.run(run())


def test_a_write_whose_reply_was_lost_is_not_written_twice() -> None:
    async def run() -> None:
        async with postgres_store(LosesReplies) as store:
            assert isinstance(store, LosesReplies)
            store.replies_to_lose = 1
            await store.create_table(TABLE, commit("a"))
            store.replies_to_lose = 1
            await store.append(TABLE.id, 1, commit("b", "c"))
            assert await seqs(store) == [(1, "a"), (2, "b"), (3, "c")]

    asyncio.run(run())


def test_a_write_whose_retry_is_lost_too_is_in_doubt_until_asked() -> None:
    async def run() -> None:
        async with postgres_store(LosesReplies) as store:
            assert isinstance(store, LosesReplies)
            await store.create_table(TABLE, commit("a"))
            store.replies_to_lose = 2
            with pytest.raises(InDoubt):
                await store.append(TABLE.id, 1, commit("b"))
            assert await store.has(TABLE.id, "b")
            assert await seqs(store) == [(1, "a"), (2, "b")]

    asyncio.run(run())


def test_a_database_that_cannot_be_reached_stops_the_start() -> None:
    async def run() -> None:
        store = PostgresStore("postgresql://nobody@127.0.0.1:1/none", timeout=1)
        with pytest.raises(Exception, match="pool"):
            await store.open()
        await store.close()

    asyncio.run(run())


def test_a_commit_is_all_or_nothing() -> None:
    async def run() -> None:
        async with postgres_store() as store:
            await store.create_table(TABLE, commit("a"))
            before = await store.load(TABLE.code_hash)
            twice = commit("b", "c", move=9, seats=(ANN, ANN))  # no seat is held twice
            with pytest.raises(StoreError):
                await store.append(TABLE.id, 1, twice)
            assert await store.load(TABLE.code_hash) == before

    asyncio.run(run())


def test_forgetting_a_table_keeps_its_rows() -> None:
    async def run() -> None:
        async with postgres_store() as store:
            await store.create_table(TABLE, commit("a"))
            await store.forget(TABLE.id)
            assert await seqs(store) == [(1, "a")]

    asyncio.run(run())


def test_a_whole_game_is_rebuilt_from_what_postgres_holds() -> None:
    async def run() -> None:
        async with postgres_store() as store:
            tables = Tables(settings=Settings(winning_score=10), store=store)
            table = await play_a_game(tables, 1)
            loaded = await store.load(digest(table.code))
            assert loaded is not None
            assert replay(loaded).state == table.state
            assert loaded.move == table.move and len(loaded.events) == table.seq
            assert [s.token_hash for s in loaded.seats] == [
                digest(table.players[s].token) for s in range(4)
            ]

    asyncio.run(run())


def test_an_error_from_the_database_is_a_store_error() -> None:
    async def run() -> None:
        async with postgres_store() as store:
            with pytest.raises(StoreError):
                await store.has(TABLE.id, "\x00")  # Postgres refuses a NUL byte

    asyncio.run(run())
