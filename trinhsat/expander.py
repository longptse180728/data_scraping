from trinhsat.keywords import order_keywords
from trinhsat.textnorm import norm_term


def pick_expansions(cands: list[dict], existing_terms: set[str], per_run: int, remaining_today: int,
                    max_depth: int, max_roots: int = 3) -> list[dict]:
    """Bỏ qua thực thể quá chung: xuất hiện cùng từ max_roots từ khóa gốc khác nhau trở lên (vd. "Hà Nội")."""
    limit = max(0, min(per_run, remaining_today))
    seen = set(existing_terms)
    out: list[dict] = []
    for cand in cands:
        if len(out) >= limit:
            break
        term = norm_term(cand["name"])
        depth = cand["keyword_depth"] + 1
        if not term or term in seen or depth > max_depth or cand.get("n_roots", 1) >= max_roots:
            continue
        seen.add(term)
        out.append({"term": term, "parent_id": cand["keyword_id"], "depth": depth})
    return out


def over_cap(rows: list[dict], cap: int) -> list[int]:
    """Id các từ khóa 'auto' ưu tiên thấp nhất cần tắt để số đang bật ≤ cap."""
    excess = len(rows) - cap
    if excess <= 0:
        return []
    drop: list[int] = []
    for r in reversed(order_keywords(rows, len(rows))):
        if len(drop) >= excess:
            break
        if r["origin"] == "auto":
            drop.append(r["id"])
    return drop
