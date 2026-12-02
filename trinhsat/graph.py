import math
from dataclasses import dataclass


def idf(n_docs: int, df: int) -> float:
    if n_docs <= 0:
        return 0.0
    return max(0.0, math.log(n_docs / (1 + df)))


def weighted_jaccard(a: dict, b: dict) -> float:
    keys = a.keys() | b.keys()
    if not keys:
        return 0.0
    w = {**b, **a}
    union = sum(w[k] for k in keys)
    if union <= 0:
        return 0.0
    return sum(w[k] for k in a.keys() & b.keys()) / union


@dataclass(frozen=True)
class LinkCandidate:
    other_id: object
    entity_score: float
    semantic_score: float

    @property
    def strength(self) -> float:
        return 0.5 * self.entity_score + 0.5 * self.semantic_score


def select_links(cands: list[LinkCandidate], min_strength: float, max_n: int) -> list[LinkCandidate]:
    keep = [c for c in cands if c.strength >= min_strength]
    keep.sort(key=lambda c: (-c.strength, str(c.other_id)))
    return keep[:max_n]
