"""What each seat may see (ADR 0002, invariant 1).

`view_for` is a pure function of the engine's state, the table's public log and who is
sitting where. It reads only the asking seat's own hand, never anyone else's, the cards set
aside, or the discards. The tests change those and check the view does not.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from chicago_euchre import (
    Bid as EngineBid,
)
from chicago_euchre import (
    Card as EngineCard,
)
from chicago_euchre import (
    Phase as EnginePhase,
)
from chicago_euchre import (
    PlaceBid,
    Rank,
    State,
    Suit,
    legal_actions,
    legal_plays,
)
from chicago_euchre.model import (
    BiddingClosed,
    BidPlaced,
    CardPlayed,
    Event,
    HandDealt,
    HandScored,
    Passed,
    TrickWon,
)

from . import messages as m

SUITS = "CDHS"


def card_out(card: EngineCard) -> m.Card:
    return m.Card(rank=int(card.rank), suit=SUITS[card.suit])  # type: ignore[arg-type]


def card_in(card: m.Card) -> EngineCard:
    return EngineCard(Suit(SUITS.index(card.suit)), Rank(card.rank))


def bid_out(bid: EngineBid) -> m.Bid:
    trump = None if bid.trump is None else SUITS[bid.trump]
    return m.Bid(tricks=bid.tricks, trump=trump, alone=bid.alone)  # type: ignore[arg-type]


def bid_in(bid: m.Bid) -> EngineBid:
    trump = None if bid.trump is None else Suit(SUITS.index(bid.trump))
    return EngineBid(bid.tricks, trump, bid.alone)


@dataclass
class Occupant:
    """Who sits in a seat, as far as a view needs to know."""

    name: str
    connected: bool


@dataclass
class PublicLog:
    """Everything about the table that was said or played face up. Never a hidden card."""

    hand_number: int = 0
    bidding: list[m.BidEntry] = field(default_factory=list)
    trick_plays: list[m.TrickPlay] = field(default_factory=list)
    last_trick: list[m.TrickPlay] = field(default_factory=list)
    last_trick_winner: int | None = None
    last_hand: m.LastHand | None = None

    def record(self, events: list[Event], state: State) -> None:
        """Take in the events of one action. `state` is the state after them."""
        for event in events:
            match event:
                case HandDealt():
                    self.hand_number += 1
                    self.bidding = []
                    self.trick_plays = []
                    # The last trick is kept: the server deals the next hand in the same
                    # action that ends the tenth trick, and the page shows it from here.
                case BidPlaced(seat, bid):
                    self.bidding.append(m.BidEntry(seat=seat, bid=bid_out(bid)))
                case Passed(seat):
                    self.bidding.append(m.BidEntry(seat=seat, bid=None))
                case BiddingClosed(None, _):
                    self.last_hand = m.LastHand(
                        thrown_in=True, contract=None, tricks=[], made=None, deltas=[]
                    )
                case CardPlayed(seat, card):
                    self.trick_plays.append(m.TrickPlay(seat=seat, card=card_out(card)))
                case TrickWon(seat, _):
                    self.last_trick = self.trick_plays
                    self.last_trick_winner = seat
                    self.trick_plays = []
                case HandScored(deltas) if state.contract and state.declarer is not None:
                    team = state.config.team_of(state.declarer)
                    self.last_hand = m.LastHand(
                        thrown_in=False,
                        contract=m.Contract(seat=state.declarer, bid=bid_out(state.contract)),
                        tricks=list(state.tricks_won),
                        made=state.tricks_won[team] >= state.contract.tricks,
                        deltas=list(deltas),
                    )
                case _:
                    pass


_PHASES: dict[EnginePhase, m.Phase] = {
    EnginePhase.DEAL: "bid",  # the server deals at once, so this is never seen
    EnginePhase.BID: "bid",
    EnginePhase.GIVE: "give",
    EnginePhase.DISCARD: "discard",
    EnginePhase.PLAY: "play",
    EnginePhase.OVER: "over",
}


def acting_seats(state: State) -> list[int]:
    if state.phase is EnginePhase.GIVE:
        return sorted(state.sitting_out - state.given)
    if state.to_act is not None:
        return [state.to_act]
    return []


def legal_moves(state: State, seat: int) -> list[m.LegalMove]:
    """What `seat` may do now. Giving and discarding are 'choose this many': any cards will do."""
    if seat not in acting_seats(state):
        return []
    none: dict[str, None] = {"bid": None, "card": None, "count": None}
    match state.phase:
        case EnginePhase.BID:
            moves = [m.LegalMove(kind="pass", **none)]
            for action in legal_actions(state, seat):
                if isinstance(action, PlaceBid):
                    moves.append(
                        m.LegalMove(kind="bid", bid=bid_out(action.bid), card=None, count=None)
                    )
            return moves
        case EnginePhase.GIVE:
            count = state.config.swap_per_partner
            return [m.LegalMove(kind="give", bid=None, card=None, count=count)]
        case EnginePhase.DISCARD:
            count = state.config.swap_per_partner * len(state.sitting_out)
            return [m.LegalMove(kind="discard", bid=None, card=None, count=count)]
        case EnginePhase.PLAY:
            return [
                m.LegalMove(kind="play", bid=None, card=card_out(c), count=None)
                for c in legal_plays(state, seat)
            ]
    return []


def view_for(
    state: State | None,
    seat: int,
    *,
    occupants: list[Occupant | None],
    log: PublicLog,
    move: int,
    token: str,
    table: str,
    ref: str,
    ack: str | None = None,
    notice: str | None = None,
) -> m.View:
    seats = len(occupants)
    common = {
        "type": "view",
        "v": m.VERSION,
        "token": token,
        "table": table,
        "ref": ref,
        "you": seat,
        "ack": ack,
        "notice": notice,
        "move": move,
    }
    if state is None:
        players = [
            m.SeatInfo(
                seat=s,
                team=s % 2,
                name=o.name if o else None,
                away=bool(o and not o.connected),
                cards=0,
                sitting_out=False,
                dealer=False,
            )
            for s, o in enumerate(occupants)
        ]
        return m.View.model_validate(
            {
                **common,
                "phase": "waiting",
                "hand_number": 0,
                "hand": [],
                "legal": [],
                "acting": [],
                "dealer": None,
                "scores": [0, 0],
                "target": 0,
                "high_bid": None,
                "bidding": [],
                "contract": None,
                "trick": [],
                "last_trick": [],
                "last_trick_winner": None,
                "players": [p.model_dump() for p in players],
                "last_hand": None,
                "winner": None,
            }
        )
    assert seats == state.config.seats
    players = [
        m.SeatInfo(
            seat=s,
            team=state.config.team_of(s),
            name=o.name if o else None,
            away=bool(o and not o.connected),
            cards=len(state.hands[s]),  # a count, never the cards
            sitting_out=s in state.sitting_out,
            dealer=s == state.dealer,
        )
        for s, o in enumerate(occupants)
    ]
    high = (
        m.Contract(seat=state.high_bidder, bid=bid_out(state.high_bid))
        if state.high_bid is not None and state.high_bidder is not None
        else None
    )
    contract = (
        m.Contract(seat=state.declarer, bid=bid_out(state.contract))
        if state.contract is not None and state.declarer is not None
        else None
    )
    return m.View(
        type="view",
        v=m.VERSION,
        token=token,
        table=table,
        ref=ref,
        you=seat,
        ack=ack,
        notice=notice,
        move=move,
        phase=_PHASES[state.phase],
        hand_number=log.hand_number,
        hand=[card_out(c) for c in sorted(state.hands[seat])],
        legal=legal_moves(state, seat),
        acting=acting_seats(state),
        dealer=state.dealer,
        scores=list(state.scores),
        target=state.settings.winning_score,
        high_bid=high,
        bidding=list(log.bidding),
        contract=contract,
        trick=[m.TrickPlay(seat=s, card=card_out(c)) for s, c in state.trick],
        last_trick=list(log.last_trick),
        last_trick_winner=log.last_trick_winner,
        players=players,
        last_hand=log.last_hand,
        winner=state.winner,
    )
