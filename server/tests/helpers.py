"""Test helpers: a random-legal-move driver over the engine, and a thin WebSocket client."""

from __future__ import annotations

import json
import random
from dataclasses import dataclass
from typing import Any

import pytest
from chicago_euchre import (
    FOUR,
    Action,
    Deal,
    Pass,
    Phase,
    PlaceBid,
    Settings,
    State,
    TableConfig,
    apply,
    legal_actions,
    new_game,
    shuffled_deck,
)
from starlette.testclient import WebSocketTestSession
from starlette.websockets import WebSocketDisconnect

from chicago_euchre_server import messages as m


def random_action(state: State, rng: random.Random, alone_bias: float = 0.4) -> Action:
    if state.phase is Phase.DEAL:
        return Deal(state.dealer, shuffled_deck(state.config, rng))
    if state.phase is Phase.GIVE:
        seat = sorted(state.sitting_out - state.given)[0]
    else:
        assert state.to_act is not None
        seat = state.to_act
    actions = legal_actions(state, seat)
    if state.phase is Phase.BID:
        bids = [a for a in actions if isinstance(a, PlaceBid)]
        if bids and rng.random() < 0.35:
            alone = [a for a in bids if a.bid.alone]
            return rng.choice(alone if alone and rng.random() < alone_bias else bids)
        return next(a for a in actions if isinstance(a, Pass))
    return rng.choice(actions)


def random_state(
    rng: random.Random,
    steps: int,
    config: TableConfig = FOUR,
    settings: Settings | None = None,
) -> State:
    """A state reached by `steps` random legal actions (stopping early if the game ends)."""
    state = new_game(config, settings)
    for _ in range(steps):
        if state.phase is Phase.OVER:
            break
        state, _ = apply(state, random_action(state, rng))
    return state


def assert_closed(ws: WebSocketTestSession, code: int) -> None:
    """Told why in a message, then closed with the same code."""
    assert m.Closing.model_validate_json(ws.receive_text()).code == code
    with pytest.raises(WebSocketDisconnect) as closed:
        ws.receive_text()
    assert closed.value.code == code


@dataclass
class Client:
    """One phone, as the tests see it: JSON in and out of a test WebSocket."""

    ws: WebSocketTestSession
    seen: list[dict[str, Any]]
    view: m.View | None = None
    closing: m.Closing | None = None
    sent: int = 0

    def hello(self, name: str, table: str | None = None, token: str | None = None) -> None:
        self.send({"type": "hello", "v": m.VERSION, "token": token, "table": table, "name": name})

    def send(self, message: dict[str, Any]) -> None:
        self.ws.send_text(json.dumps(message))

    def receive(self) -> m.View | m.Rejected:
        """The next view or refusal, checked against the schema. A `closing` is kept aside."""
        while True:
            raw = self.ws.receive_text()
            self.seen.append(json.loads(raw))
            message = m.server_message.validate_json(raw)
            if not isinstance(message, m.Closing):
                break
            self.closing = message
        if isinstance(message, m.View):
            self.view = message
        return message

    def next_view(self) -> m.View:
        message = self.receive()
        assert isinstance(message, m.View), message
        return message

    def request(self, type_: str, **fields: Any) -> None:
        self.sent += 1
        assert self.view is not None
        base: dict[str, Any] = {"type": type_, "id": f"r{self.sent}"}
        if type_ != "leave":
            base["move"] = self.view.move
        self.send({**base, **fields})


class Phone:
    """A phone that can connect, drop and reconnect with the token it kept."""

    def __init__(self, tc: Any, name: str) -> None:
        self.tc = tc
        self.name = name
        self.token: str | None = None
        self.client: Client | None = None
        self._cm: Any = None
        self.seen: list[dict[str, Any]] = []

    @property
    def connected(self) -> bool:
        return self.client is not None

    def connect(self, table: str | None) -> m.View:
        """Connect and read this phone's own first view. Others' views are the caller's to read."""
        self._cm = self.tc.websocket_connect("/ws")
        self.client = Client(self._cm.__enter__(), self.seen)
        self.client.hello(self.name, table=table, token=self.token)
        view = self.client.next_view()
        self.token = view.token
        return view

    def drop(self) -> None:
        assert self._cm is not None
        self._cm.__exit__(None, None, None)
        self._cm = None
        self.client = None

    def closed_by_server(self) -> None:
        """The server closed this phone's socket; leave the test session cleanly."""
        if self._cm is not None:
            self._cm.__exit__(None, None, None)
        self._cm = None
        self.client = None

    def next_view(self) -> m.View:
        assert self.client is not None
        return self.client.next_view()
