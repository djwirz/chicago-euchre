"""Tables, seats and turns. Memory only: a restart loses every table (ADR 0008)."""

from __future__ import annotations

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

from . import messages as m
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
    token: str
    name: str
    connection: object | None = None


@dataclass
class Table:
    code: str
    ref: str
    settings: Settings
    rng: random.Random
    clock: Callable[[], float]
    players: dict[int, Player] = field(default_factory=dict)
    state: State | None = None
    move: int = 0
    log: PublicLog = field(default_factory=PublicLog)
    last_seen: float = 0.0

    # --- seats ---------------------------------------------------------------------

    def player_with(self, token: str | None) -> Player | None:
        if token is None:
            return None
        return next(
            (p for p in self.players.values() if secrets.compare_digest(p.token, token)), None
        )

    def join(self, name: str, token: str | None) -> tuple[Player, str | None]:
        """Resume the seat a token holds, or take the lowest free one."""
        held = self.player_with(token)
        if held is not None:
            held.name = name
            return held, None
        free = [s for s in range(FOUR.seats) if s not in self.players]
        if not free:
            raise TableFull
        player = Player(free[0], secrets.token_urlsafe(24), name)
        self.players[player.seat] = player
        notice = "That seat was not found, so you have a new one." if token else None
        if self.state is None and len(self.players) == FOUR.seats:
            self._start()
        return player, notice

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

    def leave(self, player: Player) -> None:
        """Give up the seat. The next person to join inherits its hand and score."""
        self.players.pop(player.seat, None)
        player.connection = None
        event("left", table=self.ref, seat=player.seat)

    # --- game ----------------------------------------------------------------------

    def _start(self) -> None:
        self.state = new_game(FOUR, self.settings)
        self._step(Deal(self.state.dealer, shuffled_deck(FOUR, self.rng)))

    def _step(self, action: Action) -> None:
        assert self.state is not None
        self.state, events = apply(self.state, action)
        self.log.record(events, self.state)
        self.move += 1
        # The server deals every hand itself, so no player can see or steer the shuffle.
        while self.state.phase is Phase.DEAL:
            self.state, events = apply(
                self.state, Deal(self.state.dealer, shuffled_deck(FOUR, self.rng))
            )
            self.log.record(events, self.state)
            event("dealt", table=self.ref, hand=self.log.hand_number)

    def handle(self, player: Player, request: m.Request) -> m.Rejected | None:
        """Apply one request from a seated player. Nothing changes if it is refused."""
        if isinstance(request, m.Leave):
            self.leave(player)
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
            self._step(action)
        except IllegalAction as why:
            return m.Rejected(type="rejected", id=request.id, code="illegal", reason=str(why))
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
    ) -> None:
        self.settings = settings or Settings()
        self.rng = rng or random.SystemRandom()
        self.clock = clock
        self.tables: dict[str, Table] = {}
        self.counts: Counter[str] = Counter()

    def sit(
        self, code: str | None, token: str | None, name: str
    ) -> tuple[Table, Player, str | None]:
        if code is None:
            table = self._open()
        else:
            found = self.tables.get(code)
            if found is None:
                raise NoSuchTable
            table = found
        table.last_seen = self.clock()
        player, notice = table.join(name, token)
        return table, player, notice

    def _open(self) -> Table:
        if len(self.tables) >= MAX_TABLES:
            self._evict_idle()
        if len(self.tables) >= MAX_TABLES:
            raise Busy
        table = Table(
            code=secrets.token_urlsafe(16),
            ref=secrets.token_hex(4),
            settings=self.settings,
            rng=self.rng,
            clock=self.clock,
            last_seen=self.clock(),
        )
        self.tables[table.code] = table
        self.counts["tables_opened"] += 1
        event("table_opened", table=table.ref)
        return table

    def _evict_idle(self) -> None:
        now = self.clock()
        for code, table in list(self.tables.items()):
            idle = now - table.last_seen > IDLE_SECONDS
            if idle and not any(p.connection for p in table.players.values()):
                del self.tables[code]
                event("table_closed", table=table.ref)

    def stats(self) -> dict[str, int]:
        connected = sum(
            1 for t in self.tables.values() for p in t.players.values() if p.connection is not None
        )
        return {"tables": len(self.tables), "players_connected": connected, **self.counts}
