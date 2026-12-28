"""Tables, seats and turns.

Every change is decided, stored, and only then made in memory (ADR 0010, ADR 0012), so what the
players see is always what was kept. A table that is not in memory is read back from the store
(ADR 0014). With no database the store is memory too, so a restart still loses every table
(ADR 0008).
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
import secrets
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from chicago_euchre import (
    FOUR,
    Action,
    Deal,
    IllegalAction,
    Phase,
    Settings,
    State,
    apply,
    new_game,
    shuffled_deck,
)
from chicago_euchre import Discard as EngineDiscard
from chicago_euchre import Give as EngineGive
from chicago_euchre import Pass as EnginePass
from chicago_euchre import PlaceBid as EnginePlaceBid
from chicago_euchre import Play as EnginePlay
from chicago_euchre.model import Event

from . import messages as m
from .envelope import (
    RULES_VERSION,
    Origin,
    action_cause,
    config_data,
    event_entry,
    seat_left,
    seat_taken,
    settings_data,
    table_opened,
)
from .replay import Unreplayable, replay
from .store import (
    Commit,
    Entry,
    EventStore,
    InDoubt,
    MemoryStore,
    SeatRecord,
    StoreError,
    TableRecord,
    digest,
)
from .views import Occupant, PublicLog, bid_in, card_in, view_for

log = logging.getLogger("chicago_euchre")

MAX_TABLES = 200
IDLE_SECONDS = 6 * 3600.0


def event(name: str, **fields: Any) -> None:
    """One structured log line. Table and hand ids only: never names or cards."""
    log.info(json.dumps({"event": name, **fields}, separators=(",", ":")))


class TableFull(Exception):
    pass


class NoSuchTable(Exception):
    pass


class Busy(Exception):
    pass


class Bucket:
    """A token bucket: `burst` messages at once, then `per_second`."""

    def __init__(self, burst: int, per_second: float, clock: Callable[[], float] = time.monotonic):
        self.burst = float(burst)
        self.per_second = per_second
        self.clock = clock
        self.tokens = float(burst)
        self.stamp = clock()

    def allow(self) -> bool:
        now = self.clock()
        self.tokens = min(self.burst, self.tokens + (now - self.stamp) * self.per_second)
        self.stamp = now
        if self.tokens < 1:
            return False
        self.tokens -= 1
        return True


@dataclass
class Player:
    seat: int
    token_hash: str
    name: str
    token: str = ""
    """Known once its phone has shown it: a table read back from the store has only hashes."""
    connection: object | None = None


@dataclass(frozen=True)
class Step:
    """One action the engine has decided on and nobody has been told about yet."""

    action: Action
    origin: Origin
    request_id: str | None
    events: list[Event]
    state: State
    """The state after it."""

    def entries(self) -> list[Entry]:
        by = action_cause(self.action, origin=self.origin, request_id=self.request_id)
        return [event_entry(e, by) for e in self.events]


@dataclass(frozen=True)
class Unconfirmed:
    """A change that may or may not have been stored (`InDoubt`), and so is not yet made."""

    entry_id: str
    count: int
    apply: Callable[[], None]
    newcomer: Player | None
    """Who was joining. They never got their token, so their seat is given up if it was taken."""


@dataclass
class Table:
    code: str
    ref: str
    settings: Settings
    rng: random.Random
    clock: Callable[[], float]
    store: EventStore
    id: str
    """The log id (the envelope's `room`). Never sent: it is not the invite code or `ref`."""
    players: dict[int, Player] = field(default_factory=dict)
    state: State | None = None
    move: int = 0
    log: PublicLog = field(default_factory=PublicLog)
    last_seen: float = 0.0
    seq: int = 0
    """How many events are stored. 0: the table is not stored yet."""
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    """Held from reading the state to committing the change, across the store call."""
    unconfirmed: Unconfirmed | None = None
    orphan: Player | None = None
    """A seat stored for a phone that went away before it could be told its token."""

    # --- seats ---------------------------------------------------------------------

    def player_with(self, token: str | None) -> Player | None:
        if token is None:
            return None
        shown = digest(token)
        for player in self.players.values():
            if secrets.compare_digest(player.token_hash, shown):
                player.token = token
                return player
        return None

    async def join(self, name: str, token: str | None) -> tuple[Player, str | None]:
        """Resume the seat a token holds, or take the lowest free one."""
        async with self.lock:
            await self._settle()
            held = self.player_with(token)
            if held is not None:
                if held.name != name:
                    new_name = Player(held.seat, held.token_hash, name)
                    renamed = {**self.players, held.seat: new_name}
                    await self._change([], renamed, self.move, lambda: setattr(held, "name", name))
                return held, None
            free = [s for s in range(FOUR.seats) if s not in self.players]
            if not free:
                raise TableFull
            secret = secrets.token_urlsafe(24)
            player = Player(free[0], digest(secret), name, secret)
            players = {**self.players, player.seat: player}
            steps: list[Step] = []
            if self.state is None and len(players) == FOUR.seats:
                opening = new_game(FOUR, self.settings)
                deal = Deal(opening.dealer, shuffled_deck(FOUR, self.rng))
                steps = self._decide(opening, deal, origin="server")

            def seated() -> None:
                self.players[player.seat] = player
                self._commit(steps)

            await self._change(
                [seat_taken(player.seat)],
                players,
                self.move + bool(steps),
                seated,
                steps=steps,
                newcomer=player,
            )
            notice = "That seat was not found, so you have a new one." if token else None
            return player, notice

    async def abandon(self, player: Player) -> None:
        """Give up a seat just taken by a phone that closed before hearing of it.

        If that cannot be stored now, the next join or request tries again.
        """
        async with self.lock:
            self.orphan = player
            try:
                await self._settle()
            except StoreError as error:
                event("store_failed", table=self.ref, error=type(error).__name__)

    def connected(self, player: Player) -> bool:
        return player.connection is not None

    def connect(self, player: Player, connection: object) -> object | None:
        previous, player.connection = player.connection, connection
        return previous

    def disconnect(self, player: Player, connection: object) -> bool:
        """Drop a connection unless a newer one has taken the seat. True if it was current."""
        if player.connection is connection:
            player.connection = None
            return True
        return False

    async def _leave(self, player: Player, request_id: str | None) -> None:
        """Give up the seat. The next person to join inherits its hand and score."""
        players = {s: p for s, p in self.players.items() if s != player.seat}

        def left() -> None:
            del self.players[player.seat]
            player.connection = None
            event("left", table=self.ref, seat=player.seat)

        await self._change([seat_left(player.seat, request_id)], players, self.move, left)

    # --- game ----------------------------------------------------------------------

    def _decide(
        self, state: State, action: Action, *, origin: Origin, request_id: str | None = None
    ) -> list[Step]:
        """What an action would do. Changes nothing; raises IllegalAction."""
        state, events = apply(state, action)
        steps = [Step(action, origin, request_id, events, state)]
        # The server deals every hand itself, so no player can see or steer the shuffle.
        while state.phase is Phase.DEAL:
            deal = Deal(state.dealer, shuffled_deck(FOUR, self.rng))
            state, events = apply(state, deal)
            steps.append(Step(deal, "server", None, events, state))
        return steps

    async def _change(
        self,
        entries: list[Entry],
        players: dict[int, Player],
        move: int,
        apply_: Callable[[], None],
        *,
        steps: list[Step] | None = None,
        newcomer: Player | None = None,
    ) -> None:
        """Store one change, then make it with `apply_`. Raises StoreError, and then nothing
        has changed in memory."""
        entries = [*entries, *(e for step in steps or [] for e in step.entries())]
        seats = tuple(SeatRecord(p.seat, p.name, p.token_hash) for _, p in sorted(players.items()))
        if self.seq:
            try:
                await self.store.append(self.id, self.seq, Commit(tuple(entries), move, seats))
            except InDoubt:
                if entries:  # a new name alone is safe to write again
                    last = entries[-1].id
                    self.unconfirmed = Unconfirmed(last, len(entries), apply_, newcomer)
                raise
        else:  # a table that is not stored yet is not registered, so nothing to remember
            entries.insert(0, table_opened(FOUR, self.settings, first_dealer=0))
            record = TableRecord(
                id=self.id,
                code_hash=digest(self.code),
                ref=self.ref,
                config=config_data(FOUR),
                settings=settings_data(self.settings),
                rules_version=RULES_VERSION,
            )
            await self.store.create_table(record, Commit(tuple(entries), move, seats))
        self.seq += len(entries)
        apply_()

    async def _settle(self) -> None:
        """Bring memory up to the log before changing anything. The lock is held."""
        pending = self.unconfirmed
        if pending is not None:
            landed = await self.store.has(self.id, pending.entry_id)  # or raise, and ask again
            self.unconfirmed = None
            if landed:
                self.seq += pending.count
                pending.apply()
                self.orphan = pending.newcomer or self.orphan
        if self.orphan is not None:
            if self.players.get(self.orphan.seat) is self.orphan:
                await self._leave(self.orphan, None)
            self.orphan = None

    def _commit(self, steps: list[Step]) -> None:
        """Make a stored change. Synchronous, so no view ever shows half of it."""
        if not steps:
            return
        self.move += 1  # once per accepted action, and not for the deals that follow it
        for i, step in enumerate(steps):
            self.state = step.state
            self.log.record(step.events, step.state)
            if i:
                event("dealt", table=self.ref, hand=self.log.hand_number)

    async def handle(self, player: Player, request: m.Request) -> m.Rejected | None:
        """Apply one request from a seated player. Nothing changes if it is refused.

        Raises StoreError if it could not be saved; nothing has changed then either.
        """
        async with self.lock:
            await self._settle()
            if self.players.get(player.seat) is not player:  # left while this waited
                return m.Rejected(
                    type="rejected", id=request.id, code="stale", reason="You left that seat."
                )
            if isinstance(request, m.Leave):
                await self._leave(player, request.id)
                return None
            if self.state is None:
                return m.Rejected(
                    type="rejected",
                    id=request.id,
                    code="not_started",
                    reason="Waiting for four players.",
                )
            if request.move != self.move:
                return m.Rejected(
                    type="rejected", id=request.id, code="stale", reason="The table has moved on."
                )
            seat = player.seat  # always from the token, never from the message
            action: Action
            match request:
                case m.PlaceBid(bid=bid):
                    action = EnginePlaceBid(seat, bid_in(bid))
                case m.Pass():
                    action = EnginePass(seat)
                case m.Give(cards=cards):
                    action = EngineGive(seat, tuple(card_in(c) for c in cards))
                case m.Discard(cards=cards):
                    action = EngineDiscard(seat, tuple(card_in(c) for c in cards))
                case m.Play(card=card):
                    action = EnginePlay(seat, card_in(card))
            try:
                steps = self._decide(self.state, action, origin="seat", request_id=request.id)
            except IllegalAction as why:
                return m.Rejected(type="rejected", id=request.id, code="illegal", reason=str(why))
            await self._change(
                [], self.players, self.move + 1, lambda: self._commit(steps), steps=steps
            )
            return None

    # --- views ---------------------------------------------------------------------

    def view(self, player: Player, *, ack: str | None = None, notice: str | None = None) -> m.View:
        occupants: list[Occupant | None] = [
            Occupant(p.name, self.connected(p)) if (p := self.players.get(s)) else None
            for s in range(FOUR.seats)
        ]
        return view_for(
            self.state,
            player.seat,
            occupants=occupants,
            log=self.log,
            move=self.move,
            token=player.token,
            table=self.code,
            ref=self.ref,
            ack=ack,
            notice=notice,
        )


class Tables:
    """Every table on this server."""

    def __init__(
        self,
        settings: Settings | None = None,
        rng: random.Random | None = None,
        clock: Callable[[], float] = time.monotonic,
        store: EventStore | None = None,
    ) -> None:
        self.store: EventStore = store or MemoryStore()
        self.opening = 0  # tables being stored for the first time
        self.settings = settings or Settings()
        self.rng = rng or random.SystemRandom()
        self.clock = clock
        self.tables: dict[str, Table] = {}
        self.counts: Counter[str] = Counter()
        self.loading: dict[str, asyncio.Task[Table]] = {}

    async def sit(
        self, code: str | None, token: str | None, name: str
    ) -> tuple[Table, Player, str | None]:
        if code is None:
            return await self._open(token, name)
        table = self.tables.get(code) or await self._restore(code)
        table.last_seen = self.clock()
        player, notice = await table.join(name, token)
        return table, player, notice

    async def _open(self, token: str | None, name: str) -> tuple[Table, Player, str | None]:
        """A new table with its first player. It exists only once both are stored."""
        if len(self.tables) + self.opening >= MAX_TABLES:
            await self._evict_idle()
        if len(self.tables) + self.opening >= MAX_TABLES:
            raise Busy
        table = Table(
            code=secrets.token_urlsafe(16),
            ref=secrets.token_hex(4),
            settings=self.settings,
            rng=self.rng,
            clock=self.clock,
            store=self.store,
            id=secrets.token_urlsafe(16),
            last_seen=self.clock(),
        )
        self.opening += 1
        try:
            player, notice = await table.join(name, token)
        finally:
            self.opening -= 1
        self.tables[table.code] = table
        self.counts["tables_opened"] += 1
        event("table_opened", table=table.ref)
        return table, player, notice

    async def _restore(self, code: str) -> Table:
        """Read a table back. Phones that arrive together share one reading of it."""
        task = self.loading.get(code)
        if task is None:
            task = self.loading[code] = asyncio.create_task(self._load(code))
            task.add_done_callback(lambda _: self.loading.pop(code, None))
        return await asyncio.shield(task)

    async def _load(self, code: str) -> Table:
        started = time.perf_counter()
        loaded = await self.store.load(digest(code))
        if loaded is None or loaded.frozen:
            raise NoSuchTable
        record = loaded.table
        try:
            found = replay(loaded)
        except Unreplayable as error:
            await self.store.freeze(record.id)
            event("table_frozen", table=record.ref, why=error.why, seq=error.seq)
            raise NoSuchTable from None
        if len(self.tables) + self.opening >= MAX_TABLES:
            await self._evict_idle()
        if len(self.tables) + self.opening >= MAX_TABLES:
            raise Busy
        table = self.tables[code] = Table(
            code=code,
            ref=record.ref,
            settings=found.settings,
            rng=self.rng,
            clock=self.clock,
            store=self.store,
            id=record.id,
            players={s.seat: Player(s.seat, s.token_hash, s.name) for s in found.seats},
            state=found.state,
            move=found.move,
            log=found.log,
            last_seen=self.clock(),
            seq=found.seq,
        )
        ms = round((time.perf_counter() - started) * 1000)
        event("table_restored", table=table.ref, events=table.seq, ms=ms)
        return table

    def drop(self, table: Table) -> bool:
        """Forget a table that has fallen behind its log, so the next phone reads it afresh."""
        if self.tables.get(table.code) is not table:
            return False
        del self.tables[table.code]
        event("table_dropped", table=table.ref)
        return True

    async def _evict_idle(self) -> None:
        now = self.clock()
        for code, table in list(self.tables.items()):
            idle = now - table.last_seen > IDLE_SECONDS
            if idle and not any(p.connection for p in table.players.values()):
                if self.tables.pop(code, None) is None:
                    continue  # another caller dropped it while this one waited
                event("table_closed", table=table.ref)
                try:
                    await self.store.forget(table.id)
                except StoreError as error:
                    event("store_failed", table=table.ref, error=type(error).__name__)

    def stats(self) -> dict[str, int]:
        connected = sum(
            1 for t in self.tables.values() for p in t.players.values() if p.connection is not None
        )
        return {"tables": len(self.tables), "players_connected": connected, **self.counts}
