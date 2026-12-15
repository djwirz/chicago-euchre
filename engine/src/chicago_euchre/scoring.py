"""Scoring and winning (docs/rules.md, "Scoring" and "Winning")."""

from __future__ import annotations

from .config import Settings, TableConfig
from .model import Bid


def bid_level(bid: Bid, config: TableConfig, settings: Settings) -> int:
    """Where a bid ranks. Suits do not count; alone sits above 10 unless the settings say not."""
    if bid.alone and settings.alone_outranks_ten:
        return config.hand_size + 1
    return bid.tricks


def bid_made(bid: Bid, tricks_taken: int) -> bool:
    return tricks_taken >= bid.tricks


def score_hand(
    config: TableConfig,
    settings: Settings,
    bid: Bid,
    declarer: int,
    tricks_won: tuple[int, ...],
) -> tuple[int, ...]:
    """Score change per team. Extra tricks add nothing for the bidders."""
    bidders = config.team_of(declarer)
    made = bid_made(bid, tricks_won[bidders])
    value = settings.alone_value if bid.alone else bid.tricks
    deltas = [0] * config.teams
    deltas[bidders] = value if made else -value
    for team in range(config.teams):
        if team != bidders and (settings.defenders_score_every_trick or not made):
            deltas[team] = tricks_won[team]
    return tuple(deltas)


def game_winner(
    config: TableConfig,
    settings: Settings,
    bid: Bid,
    declarer: int,
    tricks_won: tuple[int, ...],
    scores: tuple[int, ...],
) -> int | None:
    """No walking out: reaching the target wins only by making your own bid or bumping the other."""
    bidders = config.team_of(declarer)
    if bid_made(bid, tricks_won[bidders]):
        return bidders if scores[bidders] >= settings.winning_score else None
    reached = [
        t for t in range(config.teams) if t != bidders and scores[t] >= settings.winning_score
    ]
    return max(reached, key=lambda t: scores[t]) if reached else None
