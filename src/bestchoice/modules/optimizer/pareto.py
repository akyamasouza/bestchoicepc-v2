from __future__ import annotations

from bestchoice.modules.optimizer.schemas import PricedCandidate


def select_pareto_frontier(
    candidates: list[PricedCandidate],
    *,
    max_items: int = 12,
    score_key: str = "composite_score",
) -> list[PricedCandidate]:
    """Select non-dominated (price vs performance) candidates plus owned items."""
    if not candidates:
        return []

    owned = [c for c in candidates if c.is_owned]
    pool = [c for c in candidates if not c.is_owned and c.price_brl > 0]
    if not pool:
        return owned

    # Sort by price ascending, then score descending
    sorted_pool = sorted(
        pool,
        key=lambda c: (c.price_brl, -float(getattr(c, score_key))),
    )

    frontier: list[PricedCandidate] = []
    best_score_so_far = -1.0
    for item in sorted_pool:
        val = float(getattr(item, score_key))
        if val > best_score_so_far:
            frontier.append(item)
            best_score_so_far = val

    if len(frontier) > max_items:
        # Sample evenly across the frontier to preserve budget diversity
        step = (len(frontier) - 1) / (max_items - 1)
        sampled = [frontier[round(i * step)] for i in range(max_items)]
        frontier = list(dict.fromkeys(sampled))

    # Merge owned items without duplicates
    seen = {c.component_id for c in owned}
    return owned + [c for c in frontier if c.component_id not in seen]
