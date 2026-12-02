import math


def hot_score(n_articles: int, n_sources: int) -> float:
    if n_articles <= 0 or n_sources <= 0:
        return 0.0
    return n_articles * (1 + math.log(n_sources))


def normalize(scores: dict) -> dict:
    top = max(scores.values(), default=0.0)
    return {k: (v / top if top else 0.0) for k, v in scores.items()}
