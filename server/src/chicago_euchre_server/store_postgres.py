"""The event store on Postgres (ADR 0010, ADR 0013). The contract is in `store.py`.

One commit is one transaction, with the table's row locked so that two writers take turns. A
database that sleeps when idle drops its connections, so a write that fails that way is tried
once more, and counts as done if the first try turns out to have landed.
"""

from __future__ import annotations

import asyncio
from collections.abc import Awaitable, Callable
from typing import Any

import psycopg
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool, PoolTimeout

from .store import (
    ENVELOPE_VERSION,
    Commit,
    Conflict,
    InDoubt,
    Loaded,
    SeatRecord,
    Stored,
    StoreError,
    TableRecord,
    now,
)

SCHEMA_VERSION = 1

# ADR 0010's shape, less the `hand` column (ADR 0013). `events` and `tables.config` and
# `settings` are wholly secret or private: nothing here is shown to anyone.
SCHEMA = """
CREATE TABLE IF NOT EXISTS tables (
    id TEXT PRIMARY KEY,
    code_hash TEXT NOT NULL UNIQUE,
    ref TEXT NOT NULL,
    config JSONB NOT NULL,
    settings JSONB NOT NULL,
    rules_version INTEGER NOT NULL,
    schema_version INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'open',
    move INTEGER NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    last_active_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS seats (
    table_id TEXT NOT NULL REFERENCES tables (id) ON DELETE CASCADE,
    seat INTEGER NOT NULL,
    name TEXT NOT NULL,
    token_hash TEXT NOT NULL,
    PRIMARY KEY (table_id, seat)
);
CREATE TABLE IF NOT EXISTS events (
    room TEXT NOT NULL REFERENCES tables (id) ON DELETE CASCADE,
    seq BIGINT NOT NULL,
    id TEXT NOT NULL UNIQUE,
    envelope INTEGER NOT NULL,
    recorded_at TEXT NOT NULL,
    type TEXT NOT NULL,
    v INTEGER NOT NULL,
    cause JSONB NOT NULL,
    data JSONB NOT NULL,
    PRIMARY KEY (room, seq)
);
"""

Connection = psycopg.AsyncConnection[Any]

# The connection went, or did not answer: worth one more try on a fresh one.
LOST = (psycopg.OperationalError, PoolTimeout, TimeoutError)


class PostgresStore:
    def __init__(self, url: str, *, schema: str | None = None, timeout: float = 15.0) -> None:
        """`timeout` bounds each try, so a silent network cannot hold a table for good.
        `schema` keeps a test's tables apart; it needs a direct (unpooled) URL."""
        self.schema = schema
        self.timeout = timeout
        # No prepared statements: a pooled Neon URL goes through PgBouncer in transaction mode.
        options: dict[str, Any] = {"prepare_threshold": None}
        if schema:
            options["options"] = f"-c search_path={schema}"
        self._pool: AsyncConnectionPool[Connection] = AsyncConnectionPool(
            url, kwargs=options, min_size=1, max_size=4, timeout=timeout, open=False
        )

    async def open(self) -> None:
        await self._pool.open(wait=True, timeout=self.timeout)

        async def create(conn: Connection) -> None:
            if self.schema:
                await conn.execute(f'CREATE SCHEMA IF NOT EXISTS "{self.schema}"')
            await conn.execute(SCHEMA)

        await self._read(create)

    async def close(self) -> None:
        await self._pool.close()

    async def _transaction[T](self, work: Callable[[Connection], Awaitable[T]]) -> T:
        async with asyncio.timeout(self.timeout):
            async with self._pool.connection() as conn, conn.transaction():
                return await work(conn)

    async def _read[T](self, work: Callable[[Connection], Awaitable[T]]) -> T:
        """A transaction that is safe to run twice."""
        try:
            try:
                return await self._transaction(work)
            except LOST:
                await self._pool.check()  # throw out every dead connection, not just one
                return await self._transaction(work)
        except (psycopg.Error, *LOST) as error:
            raise StoreError(str(error)) from error

    async def _write(
        self, table_id: str, commit: Commit, work: Callable[[Connection], Awaitable[None]]
    ) -> None:
        """`work` must do nothing, or raise, if its commit is already stored."""
        lost = False
        try:
            try:
                await self._transaction(work)
            except LOST:
                lost = True
                await self._pool.check()
                await self._transaction(work)
        except psycopg.errors.UniqueViolation as error:
            # A first try that landed makes a second one collide with itself.
            if lost and commit.entries and await self.has(table_id, commit.entries[-1].id):
                return
            raise Conflict(str(error)) from error
        except LOST as error:
            raise InDoubt(str(error)) from error
        except psycopg.Error as error:
            raise (InDoubt if lost else StoreError)(str(error)) from error

    async def has(self, table_id: str, entry_id: str) -> bool:
        async def work(conn: Connection) -> bool:
            # Taking the row lock waits out a write whose connection was lost but still runs.
            await conn.execute("SELECT 1 FROM tables WHERE id = %s FOR UPDATE", (table_id,))
            found = await conn.execute(
                "SELECT 1 FROM events WHERE room = %s AND id = %s", (table_id, entry_id)
            )
            return await found.fetchone() is not None

        return await self._read(work)

    async def create_table(self, table: TableRecord, commit: Commit) -> None:
        async def work(conn: Connection) -> None:
            await conn.execute(
                "INSERT INTO tables (id, code_hash, ref, config, settings, rules_version,"
                " schema_version, move) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    table.id,
                    table.code_hash,
                    table.ref,
                    Jsonb(table.config),
                    Jsonb(table.settings),
                    table.rules_version,
                    SCHEMA_VERSION,
                    commit.move,
                ),
            )
            await _insert(conn, table.id, 0, commit)

        await self._write(table.id, commit, work)

    async def append(self, table_id: str, expected_seq: int, commit: Commit) -> None:
        async def work(conn: Connection) -> None:
            # The update locks the table's row, so the count below cannot move under us.
            updated = await conn.execute(
                "UPDATE tables SET move = %s, last_active_at = now()"
                " WHERE id = %s AND status = 'open'",
                (commit.move, table_id),
            )
            if updated.rowcount != 1:
                raise Conflict("no such open table")
            found = await conn.execute(
                "SELECT COALESCE(MAX(seq), 0) FROM events WHERE room = %s", (table_id,)
            )
            row = await found.fetchone()
            assert row is not None
            if row[0] != expected_seq:
                if commit.entries and row[0] == expected_seq + len(commit.entries):
                    last = await conn.execute(
                        "SELECT id FROM events WHERE room = %s AND seq = %s", (table_id, row[0])
                    )
                    if await last.fetchone() == (commit.entries[-1].id,):
                        return  # a first try got through before its connection dropped
                raise Conflict(f"table is at {row[0]}, not {expected_seq}")
            await _insert(conn, table_id, expected_seq, commit)

        await self._write(table_id, commit, work)

    async def load(self, code_hash: str) -> Loaded | None:
        async def work(conn: Connection) -> Loaded | None:
            found = await conn.execute(
                "SELECT id, code_hash, ref, config, settings, rules_version, move, status"
                " FROM tables"
                " WHERE code_hash = %s FOR SHARE",
                (code_hash,),
            )
            row = await found.fetchone()
            if row is None:
                return None
            table, move, frozen = TableRecord(*row[:6]), row[6], row[7] != "open"
            seats = await conn.execute(
                "SELECT seat, name, token_hash FROM seats WHERE table_id = %s ORDER BY seat",
                (table.id,),
            )
            held = tuple([SeatRecord(*r) async for r in seats])
            events = await conn.execute(
                "SELECT envelope, id, room, seq, recorded_at, type, v, cause, data FROM events"
                " WHERE room = %s ORDER BY seq",
                (table.id,),
            )
            return Loaded(table, move, held, tuple([Stored(*r) async for r in events]), frozen)

        return await self._read(work)

    async def forget(self, table_id: str) -> None:
        """Kept, to be read back. Deleting old rows is `expire`'s job."""

    async def freeze(self, table_id: str) -> None:
        async def work(conn: Connection) -> None:
            await conn.execute("UPDATE tables SET status = 'frozen' WHERE id = %s", (table_id,))

        await self._read(work)  # safe to run twice

    async def expire(self, days: int) -> int:
        async def work(conn: Connection) -> int:
            gone = await conn.execute(
                "DELETE FROM tables WHERE last_active_at < now() - make_interval(days => %s)",
                (days,),
            )
            return gone.rowcount

        return await self._read(work)


async def _insert(conn: Connection, table_id: str, after_seq: int, commit: Commit) -> None:
    """The commit's events and seats. The seats given replace whatever was there."""
    at = now()
    async with conn.cursor() as cursor:
        await cursor.executemany(
            "INSERT INTO events (room, seq, id, envelope, recorded_at, type, v, cause, data)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            [
                (
                    table_id,
                    after_seq + i,
                    e.id,
                    ENVELOPE_VERSION,
                    at,
                    e.type,
                    e.v,
                    Jsonb(e.cause),
                    Jsonb(e.data),
                )
                for i, e in enumerate(commit.entries, start=1)
            ],
        )
        await cursor.execute("DELETE FROM seats WHERE table_id = %s", (table_id,))
        await cursor.executemany(
            "INSERT INTO seats (table_id, seat, name, token_hash) VALUES (%s, %s, %s, %s)",
            [(table_id, s.seat, s.name, s.token_hash) for s in commit.seats],
        )
