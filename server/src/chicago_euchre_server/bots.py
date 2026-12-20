"""A random legal-move player, built only from what a seat's view offers."""

from __future__ import annotations

import random
from typing import Any

from . import messages as m


def pick_request(
    view: m.View, rng: random.Random, bid_chance: float = 0.35
) -> tuple[str, dict[str, Any]]:
    """A random legal request for the seat in `view`, built only from what it was shown."""
    kinds = {x.kind for x in view.legal}
    if "pass" in kinds:
        bids = [x for x in view.legal if x.kind == "bid"]
        if bids and rng.random() < bid_chance:
            # Mostly small bids, which random play can make, so games end. Now and then any
            # bid at all, so going alone gets played too.
            small = [x for x in bids if x.bid and x.bid.tricks <= 3 and not x.bid.alone]
            alone = [x for x in bids if x.bid and x.bid.alone]
            chosen = bids if rng.random() < 0.15 or not small else small
            pick = rng.choice(alone if alone and rng.random() < 0.2 else chosen)
            assert pick.bid is not None
            return "bid", {"bid": pick.bid.model_dump()}
        return "pass", {}
    if "play" in kinds:
        pick = rng.choice([x for x in view.legal if x.kind == "play"])
        assert pick.card is not None
        return "play", {"card": pick.card.model_dump()}
    for kind in ("give", "discard"):
        if kind in kinds:
            count = next(x.count for x in view.legal if x.kind == kind)
            assert count is not None
            cards = rng.sample(view.hand, count)
            return kind, {"cards": [c.model_dump() for c in cards]}
    raise AssertionError("nothing to do")
