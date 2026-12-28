"""Where a table's log is kept (ADR 0010, ADR 0012).

A store holds, for each table, a gapless sequence of events numbered from 1, and beside it the
two things that are not events: the `move` counter and the seat records. It never sees an
invite code or a seat token, only their hashes.

**The log is secret.** It holds every hand and the deck order, so nothing read from a store may
reach a socket, a log line or an endpoint.

The contract (`tests/test_store.py`):
- `create_table` and `append` write the whole commit or nothing, and raise `StoreError`.
- Only `InDoubt` leaves it unknown which. `has` then says, by an event's id.
- `(table id, seq)` is unique. `append` raises `Conflict` unless the table is at `expected_seq`.
- The store assigns `seq` and `recorded_at`.
- A frozen table is still loaded, marked so, and takes no more writes (`Conflict`).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

ENVELOPE_VERSION = 1


def digest(secret: str) -> str:
    """What is stored in place of an invite code or a seat token. Both are random and long."""
    return hashlib.sha256(secret.encode()).hexdigest()


class StoreError(Exception):
    """The store could not do it, and wrote nothing."""


class Conflict(StoreError):
    """The table is not where the writer thought it was, or already exists."""


class InDoubt(StoreError):
    """The answer was lost, so the commit may or may not be stored. Ask `has` before going on."""


@dataclass(frozen=True)
class Entry:
    """One event to write."""

    id: str
    type: str
    v: int
    cause: dict[str, Any]
    data: dict[str, Any]


@dataclass(frozen=True)
class Stored:
    """An event as read back: the envelope (docs/events.md)."""

    envelope: int
    id: str
    room: str
    seq: int
    recorded_at: str
    type: str
    v: int
    cause: dict[str, Any]
    data: dict[str, Any]


@dataclass(frozen=True)
class SeatRecord:
    seat: int
    name: str
    token_hash: str


@dataclass(frozen=True)
class TableRecord:
    """What is fixed when a table is opened. `id` is the envelope's `room`, never the code."""

    id: str
    code_hash: str
    ref: str
    config: dict[str, Any]
    settings: dict[str, Any]
    rules_version: int


@dataclass(frozen=True)
class Commit:
    """Everything one change writes, together or not at all."""

    entries: tuple[Entry, ...]
    move: int
    seats: tuple[SeatRecord, ...]
    """Every held seat after the change. It replaces what was there."""


@dataclass(frozen=True)
class Loaded:
    table: TableRecord
    move: int
    seats: tuple[SeatRecord, ...]
    events: tuple[Stored, ...]
    frozen: bool = False


class EventStore(Protocol):
    async def open(self) -> None:
        """Get ready, or raise. Called once before anything else."""

    async def close(self) -> None: ...

    async def has(self, table_id: str, entry_id: str) -> bool:
        """Is this event stored? Waits for any write to the table still under way."""

    async def create_table(self, table: TableRecord, commit: Commit) -> None:
        """Make a table with its first events."""

    async def append(self, table_id: str, expected_seq: int, commit: Commit) -> None:
        """Add the commit's events as `expected_seq + 1` onwards."""

    async def load(self, code_hash: str) -> Loaded | None:
        """The table for an invite code, if there is one."""

    async def forget(self, table_id: str) -> None:
        """The server has dropped an idle table from memory. A durable store keeps it."""

    async def freeze(self, table_id: str) -> None:
        """Its log does not replay: keep it as it is, and write nothing more to it."""

    async def expire(self, days: int) -> int:
        """Delete tables with no move or seat change for this many days. How many went."""


@dataclass
class _Held:
    table: TableRecord
    move: int
    seats: tuple[SeatRecord, ...]
    # One JSON text per event, as a database would hold it: nothing is shared with the caller.
    rows: list[str]
    frozen: bool = False


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _rows(table_id: str, after_seq: int, entries: tuple[Entry, ...]) -> list[str]:
    at = now()
    return [
        json.dumps(
            {
                "envelope": ENVELOPE_VERSION,
                "id": entry.id,
                "room": table_id,
                "seq": after_seq + i,
                "recorded_at": at,
                "type": entry.type,
                "v": entry.v,
                "cause": entry.cause,
                "data": entry.data,
            },
            sort_keys=True,
            separators=(",", ":"),
        )
        for i, entry in enumerate(entries, start=1)
    ]


class MemoryStore:
    """The store when there is no database: a restart loses it, and so does `forget`."""

    def __init__(self) -> None:
        self._tables: dict[str, _Held] = {}
        self._codes: dict[str, str] = {}

    async def open(self) -> None:
        pass

    async def close(self) -> None:
        pass

    async def has(self, table_id: str, entry_id: str) -> bool:
        held = self._tables.get(table_id)
        return held is not None and any(json.loads(row)["id"] == entry_id for row in held.rows)

    async def create_table(self, table: TableRecord, commit: Commit) -> None:
        if table.id in self._tables or table.code_hash in self._codes:
            raise Conflict("table or code already used")
        rows = _rows(table.id, 0, commit.entries)
        self._tables[table.id] = _Held(table, commit.move, commit.seats, rows)
        self._codes[table.code_hash] = table.id

    async def append(self, table_id: str, expected_seq: int, commit: Commit) -> None:
        held = self._tables.get(table_id)
        if held is None:
            raise Conflict("no such table")
        if held.frozen:
            raise Conflict("the table is frozen")
        if len(held.rows) != expected_seq:
            raise Conflict(f"table is at {len(held.rows)}, not {expected_seq}")
        held.rows.extend(_rows(table_id, expected_seq, commit.entries))
        held.move, held.seats = commit.move, commit.seats

    async def load(self, code_hash: str) -> Loaded | None:
        table_id = self._codes.get(code_hash)
        if table_id is None:
            return None
        held = self._tables[table_id]
        events = tuple(Stored(**json.loads(row)) for row in held.rows)
        return Loaded(held.table, held.move, held.seats, events, held.frozen)

    async def freeze(self, table_id: str) -> None:
        if table_id in self._tables:
            self._tables[table_id].frozen = True

    async def expire(self, days: int) -> int:
        return 0  # nothing here outlives the idle tables that `forget` drops

    async def forget(self, table_id: str) -> None:
        held = self._tables.pop(table_id, None)
        if held is not None:
            del self._codes[held.table.code_hash]
