"""The FastAPI app: one WebSocket and a health check (docs/protocol.md)."""

from __future__ import annotations

import asyncio
import logging
import os
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError

from . import messages
from .store import Conflict, StoreError
from .tables import Bucket, Busy, NoSuchTable, Player, Table, TableFull, Tables, event, log

MAX_MESSAGE = 4096
HELLO_SECONDS = 10.0
MAX_CONNECTIONS = 200
BURST = 30
PER_SECOND = 10.0
QUEUE = 64
KEEP_DAYS = 56  # a stored table goes eight weeks after its last move or seat change
EXPIRE_EVERY = 24 * 3600.0

# The built page, found from the repository root whatever the working directory is.
DEFAULT_STATIC = Path(__file__).resolve().parents[3] / "web" / "dist"
PLACEHOLDER = (
    "<!doctype html><html lang=en><meta charset=utf-8>"
    "<meta name=viewport content='width=device-width,initial-scale=1'>"
    "<title>Chicago euchre</title>"
    "<body style='font:16px system-ui;margin:2rem'>"
    "<h1>Chicago euchre</h1><p>The server is running. The table is not built yet.</p>"
)

# WebSocket close codes. 4000 and up are ours; docs/protocol.md lists them.
UNSUPPORTED_DATA = 1003
POLICY = 1008
TOO_BIG = 1009
TRY_LATER = 1013
WRONG_VERSION = 4000
TAKEN_OVER = 4001
LEFT = 4002
TABLE_FULL = 4003
NO_SUCH_TABLE = 4004


class Close(Exception):
    def __init__(self, code: int, reason: str) -> None:
        super().__init__(reason)
        self.code = code
        self.reason = reason


class Connection:
    """One socket's outbox. A slow phone fills its own queue and holds nobody else up."""

    def __init__(self, socket: WebSocket) -> None:
        self.socket = socket
        self.outbox: asyncio.Queue[str | Close] = asyncio.Queue(QUEUE)
        self.closing = False

    def send(self, message: messages.View | messages.Rejected) -> None:
        self._put(message.model_dump_json())

    def close(self, code: int, reason: str) -> None:
        self._put(Close(code, reason))
        self.closing = True

    def _put(self, item: str | Close) -> None:
        if self.closing:
            return
        try:
            self.outbox.put_nowait(item)
        except asyncio.QueueFull:
            # Too far behind to catch up. Drop what is waiting and let it reconnect.
            while not self.outbox.empty():
                self.outbox.get_nowait()
            self.outbox.put_nowait(Close(TRY_LATER, "fell behind"))
            self.closing = True

    async def write(self) -> None:
        with suppress(RuntimeError, WebSocketDisconnect):
            while True:
                item = await self.outbox.get()
                if isinstance(item, Close):
                    await hang_up(self.socket, item.code, item.reason)
                    return
                await self.socket.send_text(item)


async def hang_up(socket: WebSocket, code: int, reason: str) -> None:
    """Say why, then close. The message is what gets through a proxy (ADR 0015)."""
    why = messages.Closing(type="closing", code=code, reason=reason)
    await socket.send_text(why.model_dump_json())
    await socket.close(code, reason)


def broadcast(table: Table, *, asker: Player | None = None, ack: str | None = None) -> None:
    """Send each connected player their own view. Nobody is ever sent the whole table."""
    for player in table.players.values():
        if isinstance(player.connection, Connection):
            player.connection.send(table.view(player, ack=ack if player is asker else None))


async def _receive(socket: WebSocket) -> messages.ClientMessageType:
    frame = await socket.receive()
    if frame["type"] == "websocket.disconnect":
        raise WebSocketDisconnect(frame.get("code", 1000))
    text = frame.get("text")
    if text is None:
        raise Close(UNSUPPORTED_DATA, "text messages only")
    if len(text) > MAX_MESSAGE:
        raise Close(TOO_BIG, "message too big")
    try:
        return messages.client_message.validate_json(text)
    except ValidationError:
        raise Close(POLICY, "not a protocol message") from None


def create_app(
    *,
    tables: Tables | None = None,
    burst: int = BURST,
    per_second: float = PER_SECOND,
    static: Path | None = None,
    keep_days: int = KEEP_DAYS,
) -> FastAPI:
    if keep_days < 1:
        raise ValueError("keep_days must be at least 1")
    _log_to_stdout()
    registry = tables if tables is not None else Tables()
    open_sockets: set[WebSocket] = set()

    async def expire_daily() -> None:
        while True:
            try:
                gone = await registry.store.expire(keep_days)
                if gone:
                    event("expired", count=gone)
            except StoreError as error:
                event("store_failed", table=None, error=type(error).__name__)
            await asyncio.sleep(EXPIRE_EVERY)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        await registry.store.open()  # an unreachable database stops the start here
        event("store", kind=type(registry.store).__name__)
        expiring = asyncio.create_task(expire_daily())
        try:
            yield
        finally:
            expiring.cancel()
            with suppress(asyncio.CancelledError):
                await expiring
            await registry.store.close()

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)

    @app.get("/healthz")
    def healthz() -> dict[str, int | str]:
        return {"status": "ok", **registry.stats()}

    def not_saved(error: StoreError, ref: str | None) -> Close:
        """Nothing changed. The client reconnects, with backoff, and gets the true view."""
        registry.counts["errors"] += 1
        # The class only: a database's message can quote a row, and rows hold cards.
        event("store_failed", table=ref, error=type(error).__name__)
        return Close(TRY_LATER, "not saved")

    def reload(table: Table) -> None:
        """This server's copy is behind the log: send every phone back to read it afresh."""
        if registry.drop(table):
            for player in table.players.values():
                if isinstance(player.connection, Connection):
                    player.connection.close(TRY_LATER, "reload")

    async def hello(socket: WebSocket) -> messages.Hello:
        try:
            first = await asyncio.wait_for(_receive(socket), HELLO_SECONDS)
        except TimeoutError:
            raise Close(POLICY, "no hello") from None
        except Close as close:
            if close.code == POLICY:  # an older client's hello lacks fields we need
                raise Close(WRONG_VERSION, "protocol version not supported") from None
            raise
        if not isinstance(first, messages.Hello):
            raise Close(POLICY, "hello comes first")
        if first.v != messages.VERSION:
            raise Close(WRONG_VERSION, "protocol version not supported")
        return first

    async def sit(socket: WebSocket, first: messages.Hello) -> tuple[Table, Player, str | None]:
        """Take a seat, watching the socket in case it closes while the seat is being stored."""
        sitting = asyncio.create_task(registry.sit(first.table, first.token, first.name))
        listening = asyncio.create_task(socket.receive())
        try:
            await asyncio.wait({sitting, listening}, return_when=asyncio.FIRST_COMPLETED)
            table, player, notice = await sitting
        finally:
            if not listening.done():
                listening.cancel()
                with suppress(asyncio.CancelledError):
                    await listening
        if listening.cancelled():
            return table, player, notice
        frame = listening.result()
        if player.token != first.token:  # a new seat, whose token nobody has been sent
            await table.abandon(player)
            broadcast(table)
        if frame["type"] == "websocket.disconnect":
            raise WebSocketDisconnect(frame.get("code", 1000))
        raise Close(POLICY, "wait for the answer")

    async def play(socket: WebSocket, connection: Connection, table: Table, player: Player) -> None:
        limit = Bucket(burst, per_second)
        while True:
            message = await _receive(socket)
            if not limit.allow():
                raise Close(POLICY, "too many messages")
            if isinstance(message, messages.Hello):
                raise Close(POLICY, "already said hello")
            if player.connection is not connection:
                raise Close(TAKEN_OVER, "opened somewhere else")
            table.last_seen = registry.clock()
            before = table.move
            try:
                refused = await table.handle(player, message)
            except Conflict as error:
                reload(table)
                raise not_saved(error, table.ref) from None
            except StoreError as error:
                raise not_saved(error, table.ref) from None
            if refused:
                registry.counts["rejected"] += 1
                connection.send(refused)
                if table.move != before:  # an earlier, unconfirmed change turned out stored
                    broadcast(table)
            elif table.players.get(player.seat) is not player:
                broadcast(table)
                raise Close(LEFT, "you left the table")
            else:
                registry.counts["moves"] += 1  # everything accepted but leaving is one
                broadcast(table, asker=player, ack=message.id)

    @app.websocket("/ws")
    async def ws(socket: WebSocket) -> None:
        await socket.accept()
        if len(open_sockets) >= MAX_CONNECTIONS:
            await hang_up(socket, TRY_LATER, "server busy")
            return
        open_sockets.add(socket)
        connection = Connection(socket)
        writer: asyncio.Task[None] | None = None
        table: Table | None = None
        player: Player | None = None
        try:
            first = await hello(socket)
            try:
                table, player, notice = await sit(socket, first)
            except NoSuchTable:
                raise Close(NO_SUCH_TABLE, "no such table") from None
            except TableFull:
                raise Close(TABLE_FULL, "the table is full") from None
            except Busy:
                raise Close(TRY_LATER, "no room just now") from None
            except Conflict as error:
                behind = registry.tables.get(first.table or "")
                if behind:
                    reload(behind)
                raise not_saved(error, None) from None
            except StoreError as error:
                raise not_saved(error, None) from None

            # One connection per seat. Take the seat first, then tell the old one to go.
            previous = table.connect(player, connection)
            if isinstance(previous, Connection):
                previous.close(TAKEN_OVER, "opened somewhere else")
            writer = asyncio.create_task(connection.write())
            event("connected", table=table.ref, seat=player.seat)
            connection.send(table.view(player, notice=notice))
            for other in table.players.values():
                if other is not player and isinstance(other.connection, Connection):
                    other.connection.send(table.view(other))
            await play(socket, connection, table, player)
        except Close as close:
            event("closed", table=table and table.ref, code=close.code, why=close.reason)
            if writer:
                connection.close(close.code, close.reason)
                await writer
            else:
                with suppress(RuntimeError, WebSocketDisconnect):
                    await hang_up(socket, close.code, close.reason)
        except WebSocketDisconnect:
            if player:
                registry.counts["disconnects"] += 1
            event("disconnected", table=table and table.ref, seat=player and player.seat)
        except Exception:
            registry.counts["errors"] += 1
            log.exception("error on table %s", table and table.ref)
            raise
        finally:
            open_sockets.discard(socket)
            if writer:
                writer.cancel()
            gone = table and player and table.disconnect(player, connection)
            if table and player and gone and table.players.get(player.seat) is player:
                broadcast(table)

    # Last, so that /ws and /healthz win. The page comes from this same server (ADR 0009).
    page = static or Path(os.environ.get("CHICAGO_STATIC", DEFAULT_STATIC))
    if page.is_dir():
        app.mount("/", StaticFiles(directory=page, html=True), name="page")
    else:

        @app.get("/", response_class=HTMLResponse)
        def placeholder() -> str:
            return PLACEHOLDER

    return app


def _log_to_stdout() -> None:
    if not log.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter("%(message)s"))
        log.addHandler(handler)
        log.setLevel(logging.INFO)
