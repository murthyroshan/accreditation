"""Resolve only active records in the requested institution."""

import math

import store


def resolve(recalled, institution):
    scores: dict[str, float | None] = {}
    for candidate in recalled[:100]:
        rid = candidate.get("ruling_id")
        if not isinstance(rid, str):
            continue
        score = candidate.get("score")
        if type(score) not in (int, float) or not math.isfinite(score):
            score = None
        prior = scores.get(rid)
        if rid not in scores or (
            score is not None and (prior is None or score > prior)
        ):
            scores[rid] = score
    if not scores:
        return scores, []
    marks = ",".join("?" for _ in scores)
    rows = store.q(
        f"SELECT * FROM rulings WHERE id IN ({marks}) AND active=1 AND institution=?",
        (*scores, institution),
    )
    return scores, rows
