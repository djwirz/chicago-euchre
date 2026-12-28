"""Protocol version 1 (docs/protocol.md). These models are its one definition (ADR 0008).

No field has a default, so every field is required on both sides. Unknown fields are refused.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter

VERSION = 1

SuitCode = Literal["C", "D", "H", "S"]
Phase = Literal["waiting", "bid", "give", "discard", "play", "over"]
TableCode = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{12,32}$")]
Name = Annotated[
    str, Field(min_length=1, max_length=12, pattern=r"^[^\x00-\x1f\x7f]*\S[^\x00-\x1f\x7f]*$")
]
MessageId = Annotated[str, Field(min_length=1, max_length=64)]
Move = Annotated[int, Field(ge=0)]
Seat = Annotated[int, Field(ge=0, le=7)]


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, frozen=True)


class Card(Message):
    rank: Annotated[int, Field(ge=7, le=14)]
    """7 to 10, then 11 jack, 12 queen, 13 king, 14 ace."""
    suit: SuitCode


class Bid(Message):
    tricks: Annotated[int, Field(ge=1, le=10)]
    trump: SuitCode | None
    """null is no-trump."""
    alone: bool


# --- client to server ------------------------------------------------------------------


class Hello(Message):
    """The first message on a connection."""

    type: Literal["hello"]
    v: int
    token: Annotated[str, Field(max_length=128)] | None
    """The seat token from last time, to resume that seat."""
    table: TableCode | None
    """The code from the invite link, or null to open a new table."""
    name: Name
    """What the others see. Never logged."""


class PlaceBid(Message):
    type: Literal["bid"]
    id: MessageId
    move: Move
    bid: Bid


class Pass(Message):
    type: Literal["pass"]
    id: MessageId
    move: Move


class Give(Message):
    type: Literal["give"]
    id: MessageId
    move: Move
    cards: Annotated[list[Card], Field(max_length=8)]


class Discard(Message):
    type: Literal["discard"]
    id: MessageId
    move: Move
    cards: Annotated[list[Card], Field(max_length=8)]


class Play(Message):
    type: Literal["play"]
    id: MessageId
    move: Move
    card: Card


class Leave(Message):
    type: Literal["leave"]
    id: MessageId


Request = Annotated[PlaceBid | Pass | Give | Discard | Play | Leave, Field(discriminator="type")]
ClientMessage = Annotated[
    Hello | PlaceBid | Pass | Give | Discard | Play | Leave, Field(discriminator="type")
]
ClientMessageType = Hello | PlaceBid | Pass | Give | Discard | Play | Leave
client_message: TypeAdapter[ClientMessageType] = TypeAdapter(ClientMessage)

# --- server to client ------------------------------------------------------------------


class Contract(Message):
    seat: Seat
    bid: Bid


class BidEntry(Message):
    seat: Seat
    bid: Bid | None
    """null is a pass."""


class TrickPlay(Message):
    seat: Seat
    card: Card


class SeatInfo(Message):
    seat: Seat
    team: int
    name: str | None
    """null when nobody holds the seat."""
    away: bool
    """Held, but no phone connected."""
    cards: int
    """How many cards they hold. Never which."""
    sitting_out: bool
    dealer: bool


class LegalMove(Message):
    """Something you may do now. `give` and `discard` mean: choose exactly `count` cards."""

    kind: Literal["bid", "pass", "play", "give", "discard"]
    bid: Bid | None
    card: Card | None
    count: int | None


class LastHand(Message):
    thrown_in: bool
    contract: Contract | None
    tricks: list[int]
    """Tricks taken by each team, empty on a throw-in."""
    made: bool | None
    deltas: list[int]


class View(Message):
    """The whole table as one seat may see it. Replace what you had."""

    type: Literal["view"]
    v: int
    token: str
    """Keep this to come back to the seat. It is a secret."""
    table: TableCode
    """The code for the invite link. Also a secret."""
    ref: str
    """The table's id in the server's logs. It lets nobody join."""
    you: Seat
    ack: MessageId | None
    notice: str | None
    move: Move
    phase: Phase
    hand_number: int
    hand: list[Card]
    """Your cards, and only yours."""
    legal: list[LegalMove]
    acting: list[Seat]
    """The seats that may act now."""
    dealer: Seat | None
    scores: list[int]
    target: int
    high_bid: Contract | None
    bidding: list[BidEntry]
    contract: Contract | None
    trick: list[TrickPlay]
    last_trick: list[TrickPlay]
    last_trick_winner: Seat | None
    players: list[SeatInfo]
    last_hand: LastHand | None
    winner: int | None
    """The winning team once the game is over."""


class Rejected(Message):
    type: Literal["rejected"]
    id: MessageId
    code: Literal["stale", "illegal", "not_started"]
    reason: str
    """For showing to the player."""


class Closing(Message):
    """The server is about to close this connection, and why.

    A close frame the server sends does not reach the client through the live host's proxy,
    so the code travels here too (ADR 0015). Close your end on receiving this.
    """

    type: Literal["closing"]
    code: int
    """One of the close codes in docs/protocol.md."""
    reason: str


ServerMessage = Annotated[View | Rejected | Closing, Field(discriminator="type")]
server_message: TypeAdapter[View | Rejected | Closing] = TypeAdapter(ServerMessage)
